"""Socket event handlers for combat realtime updates."""
from datetime import datetime, timezone

from flask_socketio import emit, join_room


def register_socketio_events(socketio):
    @socketio.on("join_combat")
    def handle_join(data):
        # Lot A (2026-12-22) : payload tolérant (avant : KeyError si
        # 'combat_id' absent -> handler en erreur, room jamais rejointe)
        # et accusé 'sync_ack' pour l'indicateur de fraîcheur client.
        # Les clients réémettent cet événement à CHAQUE (re)connexion
        # (voir static/js/combat_sync.js) : rejoindre une room déjà
        # rejointe est sans effet, l'opération est idempotente.
        try:
            combat_id = int((data or {}).get("combat_id"))
        except (TypeError, ValueError):
            return
        join_room(f"combat_{combat_id}")
        emit("sync_ack", {
            "combat_id": combat_id,
            "server_time": datetime.now(timezone.utc).isoformat(),
        })
