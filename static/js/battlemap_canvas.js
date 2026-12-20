/*
 * Refonte lots 3-4 — Moteur battle map canvas (ExalQuest)
 * ======================================================
 * Rendu canvas unique pour la battle map, utilisé par la vue MJ
 * (combat.html) et la vue joueur (combat_player.html), UNIQUEMENT quand
 * le média de fond est une image. Pour une vidéo, les templates
 * conservent l'ancien rendu (<video> + tokens DOM) intact.
 *
 * Format des positions (INCHANGÉ, celui de Combat.battlemap_tokens_json) :
 *   { "<combatant_id>": { "x": <0-100>, "y": <0-100> }, ... }
 * x/y sont des POURCENTAGES relatifs au plateau (largeur/hauteur du
 * conteneur), exactement comme l'ancien positionnement CSS en %.
 * Aucune conversion de format n'est persistée : la conversion % <-> pixels
 * du canvas se fait uniquement à l'affichage et au glisser.
 *
 * Fonctionnalités :
 *  - fond image dessiné en "contain" (jamais étiré, bandes neutres) ;
 *  - tokens dessinés (cercle, portrait si disponible, sinon initiale /
 *    token_label sur fond coloré déterministe dérivé de l'id) ;
 *  - grille vectorielle par-dessus le fond, taille de case réglable
 *    (boutons +/-, champ nombre, valeur persistée en localStorage) ;
 *  - aimantation des tokens à la grille (activable, activée par défaut) ;
 *  - zoom molette + pincement, déplacement (pan) de la vue ;
 *  - outil de mesure (mode dédié, clic-glisser) : distance en cases et
 *    en pieds (1 case = 5 pieds), affichée en direct ;
 *  - déplacement de token au glisser (droits décidés par l'appelant via
 *    canDrag) ; à la fin du glisser, l'appelant reçoit le DIFF du seul
 *    token déplacé via onTokenMoved(tokenId, xPct, yPct).
 *
 * Repli : si le canvas n'est pas supporté ou si le JSON des tokens est
 * invalide, BattlemapCanvas.create() renvoie null et le template garde
 * l'ancien rendu DOM (présent dans la page, masqué seulement quand le
 * canvas prend le relais).
 */
(function (global) {
    'use strict';

    var GRID_STORAGE_KEY = 'exalquest-battlemap-grid-px';
    var SNAP_STORAGE_KEY = 'exalquest-battlemap-snap';
    var DEFAULT_GRID_PX = 50;
    var MIN_GRID_PX = 10;
    var MAX_GRID_PX = 200;
    var TOKEN_COLORS = [
        '#b33939', '#227093', '#218c74', '#8854d0', '#cd6133',
        '#474787', '#2d98da', '#20bf6b', '#a55eea', '#4b6584'
    ];

    function clamp(value, min, max) {
        return Math.max(min, Math.min(max, value));
    }

    function colorForId(id) {
        var n = Math.abs(parseInt(id, 10) || 0);
        return TOKEN_COLORS[n % TOKEN_COLORS.length];
    }

    function loadGridPx() {
        try {
            var raw = parseInt(global.localStorage.getItem(GRID_STORAGE_KEY), 10);
            if (Number.isFinite(raw)) {
                return clamp(raw, MIN_GRID_PX, MAX_GRID_PX);
            }
        } catch (error) { /* stockage indisponible : valeur par défaut */ }
        return DEFAULT_GRID_PX;
    }

    function loadSnap() {
        try {
            var raw = global.localStorage.getItem(SNAP_STORAGE_KEY);
            if (raw !== null) {
                return raw === '1';
            }
        } catch (error) { /* stockage indisponible */ }
        return true; // aimantation activée par défaut
    }

    function BattlemapCanvas(options) {
        this.board = options.board;                 // conteneur (position: relative)
        // Le module crée son propre <canvas> dans le plateau et signale
        // la prise de relais par une classe : l'ancien rendu DOM (repli)
        // est alors masqué par CSS, sans être supprimé de la page.
        this.wrap = document.createElement('div');
        this.wrap.className = 'battlemap-canvas-wrap';
        this.canvas = document.createElement('canvas');
        this.canvas.className = 'battlemap-canvas';
        this.canvas.setAttribute('aria-label', 'Battle map (canvas)');
        this.wrap.appendChild(this.canvas);
        this.board.appendChild(this.wrap);
        this.board.classList.add('battlemap-board--canvas-active');
        this.ctx = this.canvas.getContext('2d');
        this.combatants = options.combatants || []; // [{id,label,name,portraitUrl,type}]
        this.tokens = options.tokens || {};         // {"<id>": {x: %, y: %}}
        this.canDrag = options.canDrag || function () { return false; };
        this.onTokenMoved = options.onTokenMoved || function () {};
        this.activeId = options.activeId || null;
        this.states = {};                           // {id: {dead, fled}}
        (options.combatants || []).forEach(function (c) {
            this.states[c.id] = { dead: !!c.dead, fled: !!c.fled };
        }, this);

        this.gridPx = loadGridPx();
        this.snap = loadSnap();
        this.mode = 'move';                         // 'move' | 'measure'

        // Vue (viewport) : scale + translation, en pixels CSS du plateau.
        this.view = { scale: 1, ox: 0, oy: 0 };
        this.width = 0;   // taille CSS du plateau
        this.height = 0;

        this.background = null;                     // HTMLImageElement
        this.backgroundRect = null;                 // {x,y,w,h} monde (contain)
        this.portraits = {};                        // {id: HTMLImageElement}

        this.pointers = new Map();                  // pointerId -> {x, y}
        this.dragToken = null;                      // {id, dx, dy} en monde
        this.panStart = null;                       // {x, y, ox, oy}
        this.pinchStart = null;                     // {dist, scale, cx, cy, ox, oy}
        this.measure = null;                        // {x1, y1, x2, y2} en monde

        this._bindEvents();
        this._loadPortraits();
        if (options.mediaUrl) {
            this.setBackground(options.mediaUrl);
        }
        this.resize();
    }

    /* ---------- Création / repli ---------- */

    BattlemapCanvas.create = function (options) {
        try {
            if (!options || !options.board) {
                return null;
            }
            // JSON des tokens invalide -> repli sur l'ancien rendu.
            if (typeof options.tokens !== 'object' || options.tokens === null || Array.isArray(options.tokens)) {
                return null;
            }
            var probe = document.createElement('canvas');
            if (!probe.getContext || !probe.getContext('2d')) {
                return null;
            }
            return new BattlemapCanvas(options);
        } catch (error) {
            if (global.console) { console.error('Battlemap canvas indisponible, repli DOM.', error); }
            return null;
        }
    };

    // Désactivation (ex. le MJ remplace l'image par une vidéo en cours de
    // session) : le canvas se retire et l'ancien rendu DOM redevient
    // visible, exactement comme le repli initial.
    BattlemapCanvas.prototype.destroy = function () {
        if (this._resizeObserver) {
            this._resizeObserver.disconnect();
        }
        if (this.wrap && this.wrap.parentNode) {
            this.wrap.parentNode.removeChild(this.wrap);
        }
        this.board.classList.remove('battlemap-board--canvas-active');
    };

    /* ---------- Données ---------- */

    BattlemapCanvas.prototype.setBackground = function (url) {
        if (!url) {
            this.background = null;
            this.backgroundRect = null;
            this.draw();
            return;
        }
        if (this._backgroundUrl === url && this.background) {
            return;
        }
        this._backgroundUrl = url;
        var img = new Image();
        img.onload = function () {
            this.background = img;
            this._computeBackgroundRect();
            this.draw();
        }.bind(this);
        img.onerror = function () {
            this.background = null;
            this.backgroundRect = null;
            this.draw();
        }.bind(this);
        img.src = url;
    };

    BattlemapCanvas.prototype._loadPortraits = function () {
        this.combatants.forEach(function (c) {
            if (!c.portraitUrl) { return; }
            var img = new Image();
            img.onload = function () { this.draw(); }.bind(this);
            this.portraits[c.id] = img;
            img.src = c.portraitUrl;
        }, this);
    };

    BattlemapCanvas.prototype.setCombatants = function (combatants, activeId) {
        this.combatants = combatants || [];
        this.activeId = activeId || null;
        this.combatants.forEach(function (c) {
            this.states[c.id] = { dead: !!c.dead, fled: !!c.fled };
        }, this);
        this._loadPortraits();
        this.draw();
    };

    BattlemapCanvas.prototype.setTokens = function (tokens) {
        if (tokens && typeof tokens === 'object' && !Array.isArray(tokens)) {
            this.tokens = tokens;
            this.draw();
        }
    };

    // Réception d'un DIFF distant (Socket.IO) : un seul token à jour.
    BattlemapCanvas.prototype.setTokenPosition = function (tokenId, xPct, yPct) {
        this.tokens[String(tokenId)] = {
            x: clamp(Number(xPct) || 0, 0, 100),
            y: clamp(Number(yPct) || 0, 0, 100)
        };
        this.draw();
    };

    BattlemapCanvas.prototype.defaultPosition = function (index) {
        return { x: 8 + index * 6, y: 10 + (index % 5) * 15 };
    };

    BattlemapCanvas.prototype.tokenWorldPos = function (combatant, index) {
        var pos = this.tokens[String(combatant.id)] || this.defaultPosition(index);
        return {
            x: (clamp(Number(pos.x) || 0, 0, 100) / 100) * this.width,
            y: (clamp(Number(pos.y) || 0, 0, 100) / 100) * this.height
        };
    };

    /* ---------- Vue / coordonnées ---------- */

    BattlemapCanvas.prototype.resize = function () {
        var rect = this.board.getBoundingClientRect();
        this.width = Math.max(1, rect.width);
        this.height = Math.max(1, rect.height);
        var dpr = global.devicePixelRatio || 1;
        this.canvas.width = Math.round(this.width * dpr);
        this.canvas.height = Math.round(this.height * dpr);
        this.canvas.style.width = this.width + 'px';
        this.canvas.style.height = this.height + 'px';
        this._dpr = dpr;
        this._computeBackgroundRect();
        this.draw();
    };

    BattlemapCanvas.prototype._computeBackgroundRect = function () {
        if (!this.background || !this.background.naturalWidth) {
            this.backgroundRect = null;
            return;
        }
        // "contain" : l'image n'est jamais étirée, bandes neutres si besoin.
        var scale = Math.min(
            this.width / this.background.naturalWidth,
            this.height / this.background.naturalHeight
        );
        var w = this.background.naturalWidth * scale;
        var h = this.background.naturalHeight * scale;
        this.backgroundRect = { x: (this.width - w) / 2, y: (this.height - h) / 2, w: w, h: h };
    };

    BattlemapCanvas.prototype.screenToWorld = function (sx, sy) {
        return {
            x: (sx - this.view.ox) / this.view.scale,
            y: (sy - this.view.oy) / this.view.scale
        };
    };

    BattlemapCanvas.prototype.resetView = function () {
        this.view = { scale: 1, ox: 0, oy: 0 };
        this.draw();
    };

    BattlemapCanvas.prototype.setGridPx = function (px) {
        var value = clamp(Math.round(Number(px) || DEFAULT_GRID_PX), MIN_GRID_PX, MAX_GRID_PX);
        this.gridPx = value;
        try { global.localStorage.setItem(GRID_STORAGE_KEY, String(value)); } catch (error) { /* ignore */ }
        this.draw();
        return value;
    };

    BattlemapCanvas.prototype.setSnap = function (enabled) {
        this.snap = !!enabled;
        try { global.localStorage.setItem(SNAP_STORAGE_KEY, this.snap ? '1' : '0'); } catch (error) { /* ignore */ }
    };

    BattlemapCanvas.prototype.setMode = function (mode) {
        this.mode = mode === 'measure' ? 'measure' : 'move';
        this.measure = null;
        this.canvas.style.cursor = this.mode === 'measure' ? 'crosshair' : 'grab';
        this.draw();
    };

    /* ---------- Dessin ---------- */

    BattlemapCanvas.prototype.draw = function () {
        if (!this.ctx || !this.width) { return; }
        var ctx = this.ctx;
        ctx.setTransform(this._dpr || 1, 0, 0, this._dpr || 1, 0, 0);
        ctx.clearRect(0, 0, this.width, this.height);
        ctx.fillStyle = '#2b2b30';
        ctx.fillRect(0, 0, this.width, this.height);

        ctx.save();
        ctx.translate(this.view.ox, this.view.oy);
        ctx.scale(this.view.scale, this.view.scale);

        if (this.background && this.backgroundRect) {
            var r = this.backgroundRect;
            ctx.drawImage(this.background, r.x, r.y, r.w, r.h);
        }
        this._drawGrid(ctx);
        this._drawTokens(ctx);
        this._drawMeasure(ctx);
        ctx.restore();
    };

    BattlemapCanvas.prototype._drawGrid = function (ctx) {
        var area = this.backgroundRect || { x: 0, y: 0, w: this.width, h: this.height };
        ctx.save();
        ctx.beginPath();
        ctx.rect(area.x, area.y, area.w, area.h);
        ctx.clip();
        ctx.strokeStyle = 'rgba(255, 255, 255, 0.28)';
        ctx.lineWidth = 1 / this.view.scale;
        ctx.beginPath();
        for (var x = area.x; x <= area.x + area.w + 0.5; x += this.gridPx) {
            ctx.moveTo(x, area.y);
            ctx.lineTo(x, area.y + area.h);
        }
        for (var y = area.y; y <= area.y + area.h + 0.5; y += this.gridPx) {
            ctx.moveTo(area.x, y);
            ctx.lineTo(area.x + area.w, y);
        }
        ctx.stroke();
        ctx.restore();
    };

    BattlemapCanvas.prototype.tokenRadius = function () {
        return clamp(this.gridPx * 0.42, 16, 30);
    };

    BattlemapCanvas.prototype._drawTokens = function (ctx) {
        var radius = this.tokenRadius();
        this.combatants.forEach(function (c, index) {
            var pos = this.tokenWorldPos(c, index);
            var state = this.states[c.id] || {};
            var inactive = state.dead || state.fled;

            ctx.save();
            if (inactive) { ctx.globalAlpha = 0.55; }

            // Anneau d'état : jaune pour le combattant actif.
            ctx.beginPath();
            ctx.arc(pos.x, pos.y, radius + 2.5 / this.view.scale, 0, Math.PI * 2);
            ctx.fillStyle = String(this.activeId) === String(c.id) ? '#f5c542' : '#ffffff';
            ctx.fill();

            var portrait = this.portraits[c.id];
            if (portrait && portrait.complete && portrait.naturalWidth) {
                ctx.beginPath();
                ctx.arc(pos.x, pos.y, radius, 0, Math.PI * 2);
                ctx.clip();
                ctx.drawImage(portrait, pos.x - radius, pos.y - radius, radius * 2, radius * 2);
            } else {
                ctx.beginPath();
                ctx.arc(pos.x, pos.y, radius, 0, Math.PI * 2);
                ctx.fillStyle = colorForId(c.id);
                ctx.fill();
                ctx.fillStyle = '#ffffff';
                ctx.font = 'bold ' + Math.round(radius * 0.72) + 'px sans-serif';
                ctx.textAlign = 'center';
                ctx.textBaseline = 'middle';
                ctx.fillText(c.label || '?', pos.x, pos.y + 1);
            }

            if (inactive) {
                ctx.globalAlpha = 1;
                ctx.fillStyle = 'rgba(0, 0, 0, 0.45)';
                ctx.beginPath();
                ctx.arc(pos.x, pos.y, radius, 0, Math.PI * 2);
                ctx.fill();
                ctx.fillStyle = '#ffffff';
                ctx.font = Math.round(radius * 0.8) + 'px sans-serif';
                ctx.textAlign = 'center';
                ctx.textBaseline = 'middle';
                ctx.fillText(state.dead ? '💀' : '🏃', pos.x, pos.y + 1);
            }
            ctx.restore();
        }, this);
    };

    BattlemapCanvas.prototype.measureText = function () {
        if (!this.measure) { return ''; }
        var dx = this.measure.x2 - this.measure.x1;
        var dy = this.measure.y2 - this.measure.y1;
        var px = Math.sqrt(dx * dx + dy * dy);
        var cells = px / this.gridPx;
        var feet = cells * 5; // 1 case = 5 pieds
        return cells.toFixed(1).replace('.', ',') + ' cases • ' + Math.round(feet) + ' pi';
    };

    BattlemapCanvas.prototype._drawMeasure = function (ctx) {
        if (!this.measure) { return; }
        var m = this.measure;
        ctx.save();
        ctx.strokeStyle = '#f5c542';
        ctx.lineWidth = 2 / this.view.scale;
        ctx.setLineDash([8 / this.view.scale, 6 / this.view.scale]);
        ctx.beginPath();
        ctx.moveTo(m.x1, m.y1);
        ctx.lineTo(m.x2, m.y2);
        ctx.stroke();
        ctx.setLineDash([]);
        var label = this.measureText();
        ctx.font = 'bold ' + Math.round(14 / this.view.scale) + 'px sans-serif';
        var w = ctx.measureText(label).width + 12 / this.view.scale;
        var h = 22 / this.view.scale;
        var lx = (m.x1 + m.x2) / 2 - w / 2;
        var ly = (m.y1 + m.y2) / 2 - h - 6 / this.view.scale;
        ctx.fillStyle = 'rgba(0, 0, 0, 0.78)';
        ctx.fillRect(lx, ly, w, h);
        ctx.fillStyle = '#ffffff';
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillText(label, (m.x1 + m.x2) / 2, ly + h / 2);
        ctx.restore();
        if (this.measureOutput) {
            this.measureOutput.textContent = label;
        }
    };

    /* ---------- Interactions ---------- */

    BattlemapCanvas.prototype._canvasPoint = function (event) {
        var rect = this.canvas.getBoundingClientRect();
        return { x: event.clientX - rect.left, y: event.clientY - rect.top };
    };

    BattlemapCanvas.prototype._hitToken = function (world) {
        var radius = this.tokenRadius() + 4;
        for (var i = this.combatants.length - 1; i >= 0; i--) {
            var pos = this.tokenWorldPos(this.combatants[i], i);
            var dx = world.x - pos.x;
            var dy = world.y - pos.y;
            if (dx * dx + dy * dy <= radius * radius) {
                return { combatant: this.combatants[i], index: i, pos: pos };
            }
        }
        return null;
    };

    BattlemapCanvas.prototype._bindEvents = function () {
        var self = this;
        var canvas = this.canvas;
        canvas.style.touchAction = 'none';
        canvas.style.cursor = 'grab';

        if (global.ResizeObserver) {
            this._resizeObserver = new ResizeObserver(function () { self.resize(); });
            this._resizeObserver.observe(this.board);
        }
        global.addEventListener('resize', function () { self.resize(); });

        canvas.addEventListener('pointerdown', function (event) {
            canvas.setPointerCapture(event.pointerId);
            var point = self._canvasPoint(event);
            self.pointers.set(event.pointerId, point);

            if (self.pointers.size === 2) {
                // Début de pincement : on annule le glisser en cours.
                var pts = Array.from(self.pointers.values());
                self.dragToken = null;
                self.panStart = null;
                self.pinchStart = {
                    dist: Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y),
                    scale: self.view.scale,
                    cx: (pts[0].x + pts[1].x) / 2,
                    cy: (pts[0].y + pts[1].y) / 2,
                    ox: self.view.ox,
                    oy: self.view.oy
                };
                return;
            }

            var world = self.screenToWorld(point.x, point.y);
            if (self.mode === 'measure') {
                self.measure = { x1: world.x, y1: world.y, x2: world.x, y2: world.y };
                self.draw();
                return;
            }

            var hit = self._hitToken(world);
            if (hit && self.canDrag(hit.combatant.id)) {
                self.dragToken = {
                    id: hit.combatant.id,
                    index: hit.index,
                    dx: world.x - hit.pos.x,
                    dy: world.y - hit.pos.y
                };
                canvas.style.cursor = 'grabbing';
            } else {
                self.panStart = { x: point.x, y: point.y, ox: self.view.ox, oy: self.view.oy };
            }
        });

        canvas.addEventListener('pointermove', function (event) {
            if (!self.pointers.has(event.pointerId)) { return; }
            var point = self._canvasPoint(event);
            self.pointers.set(event.pointerId, point);

            if (self.pinchStart && self.pointers.size === 2) {
                var pts = Array.from(self.pointers.values());
                var dist = Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y);
                var cx = (pts[0].x + pts[1].x) / 2;
                var cy = (pts[0].y + pts[1].y) / 2;
                if (self.pinchStart.dist > 0) {
                    var newScale = clamp(self.pinchStart.scale * (dist / self.pinchStart.dist), 0.4, 4);
                    // Zoom centré sur le point de pincement initial.
                    var wx = (self.pinchStart.cx - self.pinchStart.ox) / self.pinchStart.scale;
                    var wy = (self.pinchStart.cy - self.pinchStart.oy) / self.pinchStart.scale;
                    self.view.scale = newScale;
                    self.view.ox = cx - wx * newScale;
                    self.view.oy = cy - wy * newScale;
                }
                self.draw();
                return;
            }

            var world = self.screenToWorld(point.x, point.y);
            if (self.measure && self.mode === 'measure') {
                self.measure.x2 = world.x;
                self.measure.y2 = world.y;
                self.draw();
            } else if (self.dragToken) {
                var nx = clamp(world.x - self.dragToken.dx, 0, self.width);
                var ny = clamp(world.y - self.dragToken.dy, 0, self.height);
                self.tokens[String(self.dragToken.id)] = {
                    x: (nx / self.width) * 100,
                    y: (ny / self.height) * 100
                };
                self.draw();
            } else if (self.panStart) {
                self.view.ox = self.panStart.ox + (point.x - self.panStart.x);
                self.view.oy = self.panStart.oy + (point.y - self.panStart.y);
                self.draw();
            }
        });

        var endPointer = function (event) {
            self.pointers.delete(event.pointerId);
            if (self.pointers.size < 2) { self.pinchStart = null; }

            if (self.dragToken && self.pointers.size === 0) {
                var tokenId = self.dragToken.id;
                var pos = self.tokens[String(tokenId)];
                self.dragToken = null;
                canvas.style.cursor = self.mode === 'measure' ? 'crosshair' : 'grab';
                if (pos) {
                    var xPct = clamp(Number(pos.x) || 0, 0, 100);
                    var yPct = clamp(Number(pos.y) || 0, 0, 100);
                    if (self.snap) {
                        // Aimantation : centre de la case la plus proche.
                        var wx = (xPct / 100) * self.width;
                        var wy = (yPct / 100) * self.height;
                        wx = (Math.floor(wx / self.gridPx) + 0.5) * self.gridPx;
                        wy = (Math.floor(wy / self.gridPx) + 0.5) * self.gridPx;
                        xPct = clamp((wx / self.width) * 100, 0, 100);
                        yPct = clamp((wy / self.height) * 100, 0, 100);
                        self.tokens[String(tokenId)] = { x: xPct, y: yPct };
                    }
                    self.draw();
                    // DIFF : seul le token déplacé est transmis à l'appelant.
                    self.onTokenMoved(tokenId, xPct, yPct);
                }
            }
            if (self.pointers.size === 0) {
                self.panStart = null;
            }
        };
        canvas.addEventListener('pointerup', endPointer);
        canvas.addEventListener('pointercancel', endPointer);

        canvas.addEventListener('wheel', function (event) {
            event.preventDefault();
            var point = self._canvasPoint(event);
            var world = self.screenToWorld(point.x, point.y);
            var factor = event.deltaY < 0 ? 1.1 : 0.9;
            var newScale = clamp(self.view.scale * factor, 0.4, 4);
            self.view.ox = point.x - world.x * newScale;
            self.view.oy = point.y - world.y * newScale;
            self.view.scale = newScale;
            self.draw();
        }, { passive: false });
    };

    /* ---------- Barre d'outils partagée ---------- */

    // Construit les contrôles (grille, aimantation, mesure, recentrage)
    // dans le conteneur fourni et les branche sur le moteur.
    BattlemapCanvas.prototype.buildToolbar = function (container) {
        if (!container) { return; }
        var self = this;
        container.innerHTML = '';

        var gridLabel = document.createElement('span');
        gridLabel.textContent = 'Grille (px) :';
        container.appendChild(gridLabel);

        var minus = document.createElement('button');
        minus.type = 'button';
        minus.className = 'btn-secondary';
        minus.textContent = '−';
        minus.setAttribute('aria-label', 'Réduire la taille de case');
        container.appendChild(minus);

        var input = document.createElement('input');
        input.type = 'number';
        input.min = String(MIN_GRID_PX);
        input.max = String(MAX_GRID_PX);
        input.step = '1';
        input.value = String(this.gridPx);
        input.setAttribute('aria-label', 'Taille de case en pixels');
        container.appendChild(input);

        var plus = document.createElement('button');
        plus.type = 'button';
        plus.className = 'btn-secondary';
        plus.textContent = '+';
        plus.setAttribute('aria-label', 'Augmenter la taille de case');
        container.appendChild(plus);

        var applyGrid = function (value) {
            input.value = String(self.setGridPx(value));
        };
        minus.addEventListener('click', function () { applyGrid(self.gridPx - 5); });
        plus.addEventListener('click', function () { applyGrid(self.gridPx + 5); });
        input.addEventListener('change', function () { applyGrid(input.value); });

        var snapLabel = document.createElement('label');
        var snapInput = document.createElement('input');
        snapInput.type = 'checkbox';
        snapInput.checked = this.snap;
        snapInput.addEventListener('change', function () { self.setSnap(snapInput.checked); });
        snapLabel.appendChild(snapInput);
        snapLabel.appendChild(document.createTextNode(' Aimantation grille'));
        container.appendChild(snapLabel);

        var measureBtn = document.createElement('button');
        measureBtn.type = 'button';
        measureBtn.className = 'btn-secondary';
        measureBtn.textContent = '📏 Mesurer';
        measureBtn.addEventListener('click', function () {
            var next = self.mode === 'measure' ? 'move' : 'measure';
            self.setMode(next);
            measureBtn.classList.toggle('btn-primary', next === 'measure');
            measureBtn.classList.toggle('btn-secondary', next !== 'measure');
            if (next === 'move' && self.measureOutput) {
                self.measureOutput.textContent = '';
            }
        });
        container.appendChild(measureBtn);

        var output = document.createElement('span');
        output.className = 'battlemap-measure-output';
        output.setAttribute('aria-live', 'polite');
        container.appendChild(output);
        this.measureOutput = output;

        var resetBtn = document.createElement('button');
        resetBtn.type = 'button';
        resetBtn.className = 'btn-secondary';
        resetBtn.textContent = '🎯 Recentrer';
        resetBtn.addEventListener('click', function () { self.resetView(); });
        container.appendChild(resetBtn);
    };

    global.BattlemapCanvas = BattlemapCanvas;
})(window);
