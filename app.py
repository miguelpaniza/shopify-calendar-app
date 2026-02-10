from flask import Flask, request, jsonify
from datetime import datetime
import os
import json
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

app = Flask(__name__)

SCOPES = ['https://www.googleapis.com/auth/calendar']

CALENDAR_ID = '4a56c92365b2e79d03297adf31a93f9c514a1bde6ea354c490cef17385fd6ba5@group.calendar.google.com'
EVENT_MAP_FILE = 'order_event_map.json'  # order_id -> google_event_id


def load_event_map():
    if os.path.exists(EVENT_MAP_FILE):
        try:
            with open(EVENT_MAP_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


def save_event_map(m):
    tmp = EVENT_MAP_FILE + ".tmp"
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(m, f)
    os.replace(tmp, EVENT_MAP_FILE)


def get_calendar_service():
    creds = None
    if os.path.exists('token.json'):
        creds = Credentials.from_authorized_user_file('token.json', SCOPES)
    else:
        # OJO: esto en Render no es ideal porque requiere flujo interactivo.
        # Si ya tienes token.json en producción, perfecto.
        flow = InstalledAppFlow.from_client_secrets_file('credentials.json', SCOPES)
        creds = flow.run_local_server(port=0)
        with open('token.json', 'w') as token:
            token.write(creds.to_json())

    service = build('calendar', 'v3', credentials=creds)
    return service


def extract_delivery(data):
    """Regresa (fecha_entrega, hora_inicio, hora_fin) o ("","","")"""
    fecha_entrega = ""
    hora_entrega = ""

    for attr in (data.get('note_attributes') or []):
        if attr.get('name') == 'Delivery-Date':
            fecha_entrega = attr.get('value', '')
        elif attr.get('name') == 'Delivery-Time':
            hora_entrega = attr.get('value', '')

    if not (fecha_entrega and hora_entrega):
        return "", "", ""

    partes = hora_entrega.split('-')
    hora_inicio = partes[0].strip() if len(partes) >= 1 else ""
    hora_fin = partes[1].strip() if len(partes) >= 2 else ""

    return fecha_entrega, hora_inicio, hora_fin


def parse_times(fecha_entrega, hora_inicio, hora_fin):
    start_time = datetime.strptime(f"{fecha_entrega} {hora_inicio}", "%Y/%m/%d %I:%M %p")
    end_time = datetime.strptime(f"{fecha_entrega} {hora_fin}", "%Y/%m/%d %I:%M %p")
    return start_time, end_time


@app.route('/webhook', methods=['POST'])
def webhook():
    topic = request.headers.get("X-Shopify-Topic", "")
    webhook_id = request.headers.get("X-Shopify-Webhook-Id", "")
    data = request.get_json(silent=True) or {}

    order_id = str(data.get('id', ''))
    order_name = data.get('name', '')

    print(f"Webhook recibido topic={topic} webhook_id={webhook_id} order_id={order_id} order={order_name}")

    if not order_id:
        return jsonify({'status': 'error', 'error': 'Missing order id'}), 200

    # --- Extraer datos del pedido ---
    nombre = ""
    telefono = ""
    direccion = ""

    if data.get('customer'):
        customer = data['customer']
        nombre = f"{customer.get('first_name', '')} {customer.get('last_name', '')}".strip()

    if data.get('shipping_address'):
        address = data['shipping_address']
        telefono = address.get('phone', '') or ""
        direccion = f"{address.get('address1', '')}, {address.get('address2', '')}, {address.get('city', '')}, {address.get('province', '')}, {address.get('zip', '')}, {address.get('country', '')}"
        direccion = direccion.replace(",,", ",").replace(" ,", "")
    if not telefono and data.get('customer'):
        telefono = data['customer'].get('phone', '') or ""

    items = data.get('line_items', []) or []
    productos = "\n".join([f"{item.get('quantity', 1)}x {item.get('name', '')}" for item in items])

    # --- Fecha y hora entrega ---
    fecha_entrega, hora_inicio, hora_fin = extract_delivery(data)

    if not (fecha_entrega and hora_inicio and hora_fin):
        print("No se encontró fecha/hora de entrega, no se agenda evento.")
        return jsonify({'status': 'skipped', 'reason': 'No delivery date/time found'}), 200

    try:
        start_time, end_time = parse_times(fecha_entrega, hora_inicio, hora_fin)
    except Exception as e:
        print("Error al convertir fecha/hora:", e)
        return jsonify({'status': 'error', 'error': str(e)}), 200

    # --- Idempotencia por order_id ---
    event_map = load_event_map()
    existing_event_id = event_map.get(order_id)

    service = get_calendar_service()

    event_body = {
        'summary': f'Envío tuglobero.com {order_name}'.strip(),
        'description': f'Orden: {order_name} (ID: {order_id})\nNombre: {nombre}\nTeléfono: {telefono}\nDirección: {direccion}\nProductos:\n{productos}',
        'start': {'dateTime': start_time.isoformat(), 'timeZone': 'America/Mexico_City'},
        'end': {'dateTime': end_time.isoformat(), 'timeZone': 'America/Mexico_City'},
    }

    # Si ya existe evento para esa orden, ACTUALIZAMOS en vez de crear
    if existing_event_id:
        try:
            updated = service.events().update(
                calendarId=CALENDAR_ID,
                eventId=existing_event_id,
                body=event_body
            ).execute()
            print("Evento actualizado:", updated.get('htmlLink'))
            return jsonify({'status': 'ok', 'action': 'updated', 'event_link': updated.get('htmlLink')}), 200
        except Exception as e:
            # Si el evento ya no existe (lo borraron), lo recreamos
            print("No se pudo actualizar, se intentará crear nuevo. Error:", str(e))

    # Crear evento nuevo
    created = service.events().insert(calendarId=CALENDAR_ID, body=event_body).execute()
    event_id = created.get('id')
    event_map[order_id] = event_id
    save_event_map(event_map)

    print("Evento agendado:", created.get('htmlLink'))
    return jsonify({'status': 'ok', 'action': 'created', 'event_link': created.get('htmlLink')}), 200


@app.route('/', methods=['GET'])
def home():
    return "Servidor Shopify Webhook corriendo!"


if __name__ == '__main__':
    app.run(host="0.0.0.0", port=5050)
