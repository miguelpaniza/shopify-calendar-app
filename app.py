from flask import Flask, request, jsonify
from datetime import datetime, timedelta
import os
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from googleapiclient.discovery import build

app = Flask(__name__)

SCOPES = ['https://www.googleapis.com/auth/calendar']

def get_calendar_service():
    creds = None
    if os.path.exists('token.json'):
        creds = Credentials.from_authorized_user_file('token.json', SCOPES)
    else:
        flow = InstalledAppFlow.from_client_secrets_file('credentials.json', SCOPES)
        creds = flow.run_local_server(port=0)
        with open('token.json', 'w') as token:
            token.write(creds.to_json())
    service = build('calendar', 'v3', credentials=creds)
    return service

@app.route('/webhook', methods=['POST'])
def webhook():
    print("Webhook recibido")
    data = request.get_json()
    print(data)

    # --- Extraer datos del pedido ---
    nombre = ""
    telefono = ""
    direccion = ""
    productos = ""

    # Nombre y teléfono
    if data.get('customer'):
        customer = data['customer']
        nombre = f"{customer.get('first_name', '')} {customer.get('last_name', '')}".strip()

    # Buscar el teléfono primero en shipping_address, si no, en customer
    if data.get('shipping_address'):
        address = data['shipping_address']
        telefono = address.get('phone', '')
        direccion = f"{address.get('address1', '')}, {address.get('address2', '')}, {address.get('city', '')}, {address.get('province', '')}, {address.get('zip', '')}, {address.get('country', '')}"
        direccion = direccion.replace(",,", ",").replace(" ,", "")
    if not telefono and data.get('customer'):
        telefono = data['customer'].get('phone', '')

    items = data.get('line_items', [])
    productos = "\n".join([f"{item.get('quantity', 1)}x {item.get('name', '')}" for item in items])

    # --- Extraer fecha y hora de entrega (de note_attributes) ---
    fecha_entrega = ""
    hora_entrega = ""
    if data.get('note_attributes'):
        for attr in data['note_attributes']:
            if attr['name'] == 'Delivery-Date':
                fecha_entrega = attr['value']
            if attr['name'] == 'Delivery-Time':
                hora_entrega = attr['value']

    hora_inicio = ""
    hora_fin = ""
    if hora_entrega:
        partes = hora_entrega.split('-')
        hora_inicio = partes[0].strip()
        if len(partes) > 1:
            hora_fin = partes[1].strip()

    # Solo agenda el evento si hay fecha y horario
    if fecha_entrega and hora_inicio and hora_fin:
        try:
            start_time = datetime.strptime(f"{fecha_entrega} {hora_inicio}", "%Y/%m/%d %I:%M %p")
            end_time = datetime.strptime(f"{fecha_entrega} {hora_fin}", "%Y/%m/%d %I:%M %p")
        except Exception as e:
            print("Error al convertir fecha/hora:", e)
            return jsonify({'status': 'error', 'error': str(e)}), 200

        service = get_calendar_service()
        event = {
            'summary': 'Envío tuglobero.com',
            'description': f'Nombre: {nombre}\nTeléfono: {telefono}\nDirección: {direccion}\nProductos:\n{productos}',
            'start': {
                'dateTime': start_time.isoformat(),
                'timeZone': 'America/Mexico_City',
            },
            'end': {
                'dateTime': end_time.isoformat(),
                'timeZone': 'America/Mexico_City',
            },
        }
        event = service.events().insert(
            calendarId='4a56c92365b2e79d03297adf31a93f9c514a1bde6ea354c490cef17385fd6ba5@group.calendar.google.com',
            body=event
        ).execute()
        print("Evento agendado:", event.get('htmlLink'))
        return jsonify({'status': 'ok', 'event_link': event.get('htmlLink')}), 200
    else:
        print("No se encontró fecha/hora de entrega, no se agenda evento.")
        return jsonify({'status': 'skipped', 'reason': 'No delivery date/time found'}), 200

@app.route('/', methods=['GET'])
def home():
    return "Servidor Shopify Webhook corriendo!"

if __name__ == '__main__':
    app.run(host="0.0.0.0", port=5050)
