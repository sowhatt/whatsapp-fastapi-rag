import os
import requests


class WhatsAppNotConfigured(ValueError):
    """Outbound delivery is unavailable; no provider request has been made."""


def send_whatsapp_text_message(to: str, body: str):
    whatsapp_access_token = os.getenv("WHATSAPP_ACCESS_TOKEN", "").strip()
    whatsapp_phone_number_id = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "").strip()

    if not whatsapp_access_token:
        raise WhatsAppNotConfigured("WHATSAPP_ACCESS_TOKEN manquant")

    if not whatsapp_phone_number_id:
        raise WhatsAppNotConfigured("WHATSAPP_PHONE_NUMBER_ID manquant")

    url = f"https://graph.facebook.com/v20.0/{whatsapp_phone_number_id}/messages"

    headers = {
        "Authorization": f"Bearer {whatsapp_access_token}",
        "Content-Type": "application/json",
    }

    payload = {
        "messaging_product": "whatsapp",
        "to": to,
        "type": "text",
        "text": {"body": body},
    }

    response = requests.post(url, headers=headers, json=payload, timeout=30)

    if not response.ok:
        raise ValueError(f"WhatsApp API error {response.status_code}: {response.text}")

    return response.json()


def send_whatsapp_template_message(to: str, template: str, language: str, parameters: list[str]):
    """Message à modèle approuvé : seul type autorisé hors de la fenêtre de 24 h."""
    token = os.getenv("WHATSAPP_ACCESS_TOKEN", "").strip()
    phone_number_id = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "").strip()
    if not token:
        raise WhatsAppNotConfigured("WHATSAPP_ACCESS_TOKEN manquant")
    if not phone_number_id:
        raise WhatsAppNotConfigured("WHATSAPP_PHONE_NUMBER_ID manquant")
    if not template:
        raise WhatsAppNotConfigured("modèle de message manquant")

    version = os.getenv("WHATSAPP_GRAPH_API_VERSION", "v20.0").strip() or "v20.0"
    response = requests.post(
        f"https://graph.facebook.com/{version}/{phone_number_id}/messages",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        json={
            "messaging_product": "whatsapp",
            "to": to,
            "type": "template",
            "template": {
                "name": template,
                "language": {"code": language},
                "components": [{"type": "body", "parameters": [{"type": "text", "text": p} for p in parameters]}],
            },
        },
        timeout=20,
    )
    if not response.ok:
        try:
            error = response.json().get("error", {})
            detail = f"{error.get('code', response.status_code)}: {error.get('message', '')}"
        except ValueError:
            detail = str(response.status_code)
        raise ValueError(f"WhatsApp API error {detail}"[:300])
    return response.json()
