"""Contexte de campagne active (refonte lot 1, sous-lot 1e).

La campagne « active » est celle sur laquelle l'utilisateur travaille : elle
est mémorisée en session (clé ``active_campaign_id``), posée automatiquement
à l'ouverture d'une fiche campagne et changeable via le sélecteur de la
navigation. Toutes les lectures repassent par un contrôle d'accès : une
campagne dont l'utilisateur n'est ni MJ ni membre n'est jamais renvoyée,
même si l'id traîne en session.
"""
from flask import session

from app.application.use_cases.campaign_service import CampaignService

SESSION_KEY = 'active_campaign_id'


def set_active_campaign(user, campaign_id):
    """Active la campagne si l'utilisateur y a accès. Retourne la campagne ou None."""
    if user is None or not campaign_id:
        return None
    campaign = CampaignService.get_campaign_with_access_check(campaign_id, user.id)
    if campaign is None:
        return None
    session[SESSION_KEY] = campaign.id
    return campaign


def get_active_campaign(user):
    """Campagne active de la session, revérifiée à chaque lecture."""
    if user is None:
        return None
    campaign_id = session.get(SESSION_KEY)
    if not campaign_id:
        return None
    campaign = CampaignService.get_campaign_with_access_check(campaign_id, user.id)
    if campaign is None:
        session.pop(SESSION_KEY, None)
    return campaign


def clear_active_campaign():
    session.pop(SESSION_KEY, None)
