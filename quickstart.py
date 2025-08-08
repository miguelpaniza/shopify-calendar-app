from __future__ import print_function
import datetime
import os.path
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from googleapiclient.discovery import build

# Si modificas estos alcances, borra el archivo token.json
SCOPES = ['https://www.googleapis.com/auth/calendar']

def main():
    creds = None
    # El token.json almacena los tokens de acceso y actualización del usuario
    if os.path.exists('token.json'):
        creds = Credentials.from_authorized_user_file('token.json', SCOPES)
    # Si no hay credenciales válidas, deja que el usuario inicie sesión
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(
                'credentials.json', SCOPES)
            creds = flow.run_local_server(port=0)
        # Guarda las credenciales para la próxima vez
        with open('token.json', 'w') as token:
            token.write(creds.to_json())

    service = build('calendar', 'v3', credentials=creds)

    # Crea un evento de prueba para hoy + 1 hora, dura 30 minutos
    now = datetime.datetime.utcnow()
    start = now + datetime.timedelta(hours=1)
    end = start + datetime.timedelta(minutes=30)
    event = {
        'summary': 'Evento de prueba desde Python',
        'description': 'Este evento fue creado automáticamente.',
        'start': {
            'dateTime': start.isoformat() + 'Z',
            'timeZone': 'America/Mexico_City',
        },
        'end': {
            'dateTime': end.isoformat() + 'Z',
            'timeZone': 'America/Mexico_City',
        },
    }

    event = service.events().insert(calendarId='4a56c92365b2e79d03297adf31a93f9c514a1bde6ea354c490cef17385fd6ba5@group.calendar.google.com', body=event).execute()
    print('Evento creado: %s' % (event.get('htmlLink')))

if __name__ == '__main__':
    main()
