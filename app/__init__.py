"""Factory Pattern pour l'application Flask"""
from datetime import datetime

from flask import Flask, g, request, session
import os
from dotenv import load_dotenv

if os.environ.get("FLASK_CONFIG") in (None, "", "development"):
    load_dotenv()


def create_app(config_name='default'):
    """Factory pour créer l'application Flask"""

    template_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'templates'))
    static_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'static'))

    app = Flask(
        __name__,
        template_folder=template_dir,
        static_folder=static_dir
    )

    # Configuration
    from config import config
    app.config.from_object(config[config_name])
    if app.config.get("REQUIRE_DATABASE_URL") and not os.environ.get("DATABASE_URL"):
        raise RuntimeError("DATABASE_URL is required for preprod/production environments.")

    # Créer le dossier d'upload s'il n'existe pas
    upload_folder = os.path.abspath(
        os.path.join(os.path.dirname(__file__), '..', app.config['UPLOAD_FOLDER'])
    )
    os.makedirs(upload_folder, exist_ok=True)
    app.config['UPLOAD_FOLDER'] = upload_folder

    # Initialiser les extensions
    from app.extensions import db, socketio, mail, migrate, csrf
    db.init_app(app)
    socketio.init_app(app, cors_allowed_origins="*")
    mail.init_app(app)
    migrate.init_app(app, db)
    csrf.init_app(app)

    # Importer les modèles pour que SQLAlchemy les connaisse
    from app import models

    @app.before_request
    def load_logged_in_user():
        """Charger l'utilisateur connecté dans g avant chaque requête"""
        user_id = session.get('user_id')

        if user_id is None:
            g.current_user = None
        else:
            from app.application.use_cases.auth_service import AuthService
            g.current_user = AuthService.get_user_by_id(user_id)


    @app.before_request
    def track_request_start():
        """Stocker l'horodatage de départ pour le tracking."""
        g.request_started_at = datetime.utcnow()

    @app.after_request
    def persist_request_activity(response):
        """Persist le tracking technique des requêtes (best effort)."""
        try:
            from app.application.use_cases.admin_service import AdminService

            AdminService.log_request_activity(
                request=request,
                response=response,
                started_at=g.get('request_started_at'),
            )
        except Exception:
            app.logger.exception("Echec du tracking d'activite")

        return response

    @app.context_processor
    def inject_user():
        """Rendre current_user et ses notifications disponibles dans tous les templates"""
        current_user = g.get('current_user', None)
        unread_notifications_count = 0
        header_notifications = []

        if current_user:
            from app.application.use_cases.notification_service import NotificationService
            unread_notifications_count = NotificationService.unread_count(current_user.id)
            raw_notifications = NotificationService.list_user_notifications(current_user.id, limit=12)
            # Déduplication à l'affichage (refonte lot 1) : le panneau montrait
            # parfois deux fois la même notification (même titre, même message,
            # même horodatage). On ne masque que les doublons stricts.
            seen = set()
            header_notifications = []
            for notif in raw_notifications:
                key = (notif.title, notif.message, notif.created_at)
                if key in seen:
                    continue
                seen.add(key)
                header_notifications.append(notif)
                if len(header_notifications) >= 6:
                    break

        # Campagne active (refonte lot 1) : contexte de navigation, revérifié
        # à chaque requête par le contrôle d'accès du service campagne.
        campagne_active = None
        nav_campaigns = []
        if current_user:
            try:
                from app.utils.campaign_context import get_active_campaign
                campagne_active = get_active_campaign(current_user)
            except Exception:
                campagne_active = None
            try:
                nav_campaigns = current_user.get_campaigns()[:10]
            except Exception:
                nav_campaigns = []

        return dict(
            current_user=current_user,
            unread_notifications_count=unread_notifications_count,
            header_notifications=header_notifications,
            campagne_active=campagne_active,
            nav_campaigns=nav_campaigns,
        )

    register_blueprints(app)
    register_socketio_events()
    register_cli_commands(app)
    register_error_handlers(app)

    return app


def register_error_handlers(app):
    """Pages d'erreur dans le thème de l'application (refonte lot 1).

    Avant ce correctif, les 404/500 affichaient les pages brutes de Flask,
    hors thème, et la 500 pouvait laisser fuiter des détails techniques.
    Ici : message humain, aucun détail interne, retour vers l'accueil.
    """
    from flask import render_template

    def _render_error(template_name, status_code):
        try:
            return render_template(template_name), status_code
        except Exception:
            app.logger.exception("Echec du rendu de la page d'erreur %s", status_code)
            return (
                "<h1>ExalQuest</h1><p>Une erreur est survenue. "
                "<a href=\"/\">Retour à l'accueil</a></p>"
            ), status_code

    @app.errorhandler(403)
    def forbidden(_error):
        return _render_error('errors/403.html', 403)

    @app.errorhandler(404)
    def not_found(_error):
        return _render_error('errors/404.html', 404)

    @app.errorhandler(500)
    def internal_error(error):
        app.logger.exception("Erreur interne: %s", error)
        return _render_error('errors/500.html', 500)


def register_blueprints(app):
    """Enregistrement des blueprints via le web layer."""
    from app.web.routes import register_blueprints as register_web_blueprints
    register_web_blueprints(app)


def register_socketio_events():
    """Enregistrement des événements SocketIO via le web layer."""
    from app.extensions import socketio
    from app.web.sockets import register_all_socketio_events as register_web_socket_events
    register_web_socket_events(socketio)


def register_cli_commands(app):
    """Enregistrer les commandes CLI applicatives."""

    @app.cli.command('send-session-reminders')
    def send_session_reminders_command():
        """Envoyer les emails de rappel de session à J-7."""
        from app.application.use_cases.campaign_session_reminder_service import CampaignSessionReminderService

        result = CampaignSessionReminderService.send_weekly_session_reminders()
        app.logger.info(
            'Rappels sessions: cible=%s, trouvées=%s, envoyées=%s, échecs=%s',
            result['target_date'],
            result['sessions_found'],
            result['sessions_sent'],
            result['sessions_failed'],
        )

        print(
            f"Session reminders => target={result['target_date']} "
            f"found={result['sessions_found']} sent={result['sessions_sent']} failed={result['sessions_failed']}"
        )
