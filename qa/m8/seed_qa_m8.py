"""Datos sintéticos para el QA conjunto de M8 (supervisión), solo por la API pública.

No usa SQL ni el servicio de revocación extraordinaria. Todo lo que crea son
identidades ficticias con el prefijo `qam8`. El guion de uso está en
`docs/m8-qa-conjunto.md`.

Uso (desde la raíz del repo):

    python qa/m8/seed_qa_m8.py --api http://localhost:8000/api
    python qa/m8/seed_qa_m8.py --api http://localhost:8000/api --tag 3f9a1c

Sin `--tag` genera uno nuevo (un juego de datos nuevo). Con un `--tag` ya usado
retoma ese juego: lo que ya existe no se duplica. La contraseña de los adultos
y los PIN de los chicos se generan al azar y se guardan en
`qa/m8/out/<tag>.json` (ignorado por git). No se imprimen.

Arma:

- Familia Norte: `norte.primary` (PRIMARY), `norte.sec1` y `norte.sec2`
  (SECONDARY) sobre el chico N1. El chico N2 tiene a `norte.primary` y
  `norte.sec1`. Con tres tutores sobre N1, el PRIMARY puede revocar a un
  SECONDARY por la API ordinaria y quedan dos (receta acordada con Nico).
- Familia Sur: `sur.primary` y `sur.sec` sobre el chico S1.
- Chat N1↔N2 (misma familia) con 120 mensajes: más de dos páginas de 50.
- Chat N1↔S1 (entre familias) con 6 mensajes.
- Chat N1↔`norte.sec1` (chico↔tutor) con 4 mensajes: los demás tutores de N1
  también lo ven en Supervisión.
"""

import argparse
import json
import secrets
import string
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')

OUT_DIR = Path(__file__).resolve().parent / 'out'
DOMAIN = 'qa.heykids.test'
TRIVIAL_PINS = {'000000', '111111', '123456', '654321', '121212', '112233'}


class ApiError(Exception):
    def __init__(self, method, path, status, body):
        super().__init__(f'{method} {path} -> {status} {body}')
        self.status = status
        self.body = body


class Api:
    def __init__(self, base):
        self.base = base.rstrip('/')
        self.waited = 0

    def call(self, method, path, payload=None, token=None, ok=(200, 201, 204)):
        headers = {'Content-Type': 'application/json', 'Accept': 'application/json'}
        if token:
            headers['Authorization'] = f'Bearer {token}'
        data = json.dumps(payload).encode() if payload is not None else None
        for attempt in range(8):
            request = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    raw = response.read()
                    status, body = response.status, (json.loads(raw) if raw else None)
            except urllib.error.HTTPError as error:
                raw = error.read()
                try:
                    status, body = error.code, json.loads(raw)
                except ValueError:
                    status, body = error.code, raw[:300].decode(errors='replace')
                if status == 429:
                    # El backend limita los envíos por minuto: se respeta su
                    # Retry-After y se reintenta.
                    wait = int(error.headers.get('Retry-After') or 0) or 5 * (attempt + 1)
                    self.waited += wait
                    time.sleep(wait)
                    continue
            if status not in ok:
                raise ApiError(method, path, status, body)
            return body
        raise ApiError(method, path, 429, 'demasiados reintentos')


def new_pin():
    while True:
        pin = ''.join(secrets.choice(string.digits) for _ in range(6))
        if pin not in TRIVIAL_PINS and len(set(pin)) > 2:
            return pin


def load_state(tag):
    path = OUT_DIR / f'{tag}.json'
    if path.exists():
        return json.loads(path.read_text(encoding='utf-8'))
    return {
        'tag': tag,
        'password': secrets.token_urlsafe(12) + 'aA1',
        'adults': {},
        'children': {},
    }


def save_state(state):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / f"{state['tag']}.json"
    path.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding='utf-8')
    return path


def ensure_adult(api, state, key):
    tag = state['tag']
    adult = state['adults'].get(key) or {
        'email': f"qam8-{tag}-{key.replace('.', '-')}@{DOMAIN}",
        'alias': f"qam8{tag}{key.replace('.', '')}"[:30],
    }
    try:
        api.call('POST', '/v1/accounts/adults/register/',
                 {'email': adult['email'], 'alias': adult['alias'], 'password': state['password']})
        print(f'   adulto {key}: creado')
    except ApiError as error:
        if error.status != 400:
            raise
        print(f'   adulto {key}: ya existía')
    login = api.call('POST', '/v1/accounts/adults/login/mobile/',
                     {'email': adult['email'], 'password': state['password']})
    adult['id'] = login['user']['id']
    adult['alias'] = login['user']['alias']
    state['adults'][key] = adult
    return login['access']


def child_token(api, state, key):
    child = state['children'][key]
    return api.call('POST', '/v1/accounts/children/login/mobile/',
                    {'alias': child['alias'], 'pin': child['pin']})['access']


def ensure_family(api, token, name):
    for family in api.call('GET', '/v1/families/', token=token):
        if family['name'] == name:
            return family['id']
    return api.call('POST', '/v1/families/', {'name': name}, token=token)['id']


def ensure_child(api, state, token, family_id, key, birth_date):
    tag = state['tag']
    child = state['children'].get(key) or {'alias': f'qam8{tag}{key}', 'pin': new_pin()}
    existing = {c['alias']: c for c in api.call('GET', f'/v1/families/{family_id}/children/', token=token)}
    if child['alias'] in existing:
        child['id'] = existing[child['alias']]['id']
        print(f'   chico {key}: ya existía')
    else:
        created = api.call('POST', f'/v1/families/{family_id}/children/',
                           {'alias': child['alias'], 'birth_date': birth_date, 'pin': child['pin']}, token=token)
        child['id'] = created['id']
        print(f'   chico {key}: creado')
    child['family_id'] = family_id
    state['children'][key] = child
    save_state(state)


def ensure_guardian(api, state, primary_token, child_key, adult_key, adult_token):
    child = state['children'][child_key]
    base = f"/v1/families/{child['family_id']}/children/{child['id']}"
    adult_id = state['adults'][adult_key]['id']
    active = [g for g in api.call('GET', f'{base}/guardians/', token=primary_token) if g['status'] == 'ACTIVE']
    if any(g['guardian']['id'] == adult_id for g in active):
        print(f'   {adult_key} ya es tutor de {child_key}')
        return
    invitation = api.call('POST', f'{base}/guardian-invitations/',
                          {'invitee_email': state['adults'][adult_key]['email']}, token=primary_token)
    api.call('POST', f"/v1/families/guardian-invitations/{invitation['id']}/accept/", token=adult_token)
    print(f'   {adult_key} ahora es tutor de {child_key}')


def ensure_contact(api, state, from_key, to_key, adult_tokens):
    from_token = child_token(api, state, from_key)
    to_alias = state['children'][to_key]['alias']

    def find():
        page = api.call('GET', '/v1/contacts/', token=from_token)
        return next((c for c in page['results'] if c['alias'] == to_alias), None)

    contact = find()
    if contact is None:
        try:
            api.call('POST', '/v1/contacts/requests/by-alias/', {'alias': to_alias}, token=from_token)
        except ApiError as error:
            if error.status not in (400, 409):
                raise
        # Aprueban los tutores que tengan algo pendiente (según la regla de
        # tutela vigente puede hacer falta más de uno por lado).
        for _ in range(3):
            for token in adult_tokens:
                pending = api.call('GET', '/v1/contacts/approvals/pending/', token=token)
                for approval in pending['results']:
                    if {approval['child_alias'], approval['other_alias']} == {state['children'][from_key]['alias'], to_alias}:
                        api.call('POST', f"/v1/contacts/approvals/{approval['id']}/approve/", token=token)
            contact = find()
            if contact is not None:
                break
    if contact is None:
        raise SystemExit(f'No se pudo crear el contacto {from_key}↔{to_key}.')
    if not contact['communication_enabled']:
        raise SystemExit(f'El contacto {from_key}↔{to_key} existe pero no tiene la comunicación habilitada.')
    print(f'   contacto {from_key}↔{to_key}: listo')
    return contact['id'], from_token


def child_conversation(api, token, relationship_id):
    return api.call('POST', '/v1/messaging/conversations/resolve/', {'relationship_id': relationship_id}, token=token)['id']


def fill(api, path, senders, target, label):
    history = api.call('GET', f'{path}?limit=100', token=senders[0][1])
    have = len(history['results'])
    while history.get('next_cursor') and have < target:
        history = api.call('GET', f"{path}?limit=100&before={history['next_cursor']}", token=senders[0][1])
        have += len(history['results'])
    if have >= target:
        print(f'   {label}: ya tiene {have} mensajes')
        return
    for index in range(have, target):
        name, token = senders[index % len(senders)]
        api.call('POST', path, {'client_message_id': str(uuid.uuid4()),
                                'body': f'[QA M8] {label} · mensaje {index + 1} de {name}'}, token=token)
    print(f'   {label}: {target} mensajes')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--api', required=True, help='URL base con /api, por ejemplo http://localhost:8000/api')
    parser.add_argument('--tag', default=None, help='retoma un juego de datos ya creado')
    args = parser.parse_args()

    api = Api(args.api)
    state = load_state(args.tag or secrets.token_hex(3))
    state['api'] = args.api
    print(f"Juego de datos qam8 · tag {state['tag']}")

    print('1) Adultos')
    tokens = {key: ensure_adult(api, state, key)
              for key in ('norte.primary', 'norte.sec1', 'norte.sec2', 'sur.primary', 'sur.sec')}
    save_state(state)

    print('2) Familias y chicos')
    norte = ensure_family(api, tokens['norte.primary'], f"QA M8 Norte {state['tag']}")
    sur = ensure_family(api, tokens['sur.primary'], f"QA M8 Sur {state['tag']}")
    ensure_child(api, state, tokens['norte.primary'], norte, 'n1', '2015-03-14')
    ensure_child(api, state, tokens['norte.primary'], norte, 'n2', '2016-07-02')
    ensure_child(api, state, tokens['sur.primary'], sur, 's1', '2015-11-20')

    print('3) Tutores')
    for child_key, adult_key in (('n1', 'norte.sec1'), ('n1', 'norte.sec2'), ('n2', 'norte.sec1')):
        ensure_guardian(api, state, tokens['norte.primary'], child_key, adult_key, tokens[adult_key])
    ensure_guardian(api, state, tokens['sur.primary'], 's1', 'sur.sec', tokens['sur.sec'])

    print('4) Contactos')
    all_adults = list(tokens.values())
    n1_n2, n1_token = ensure_contact(api, state, 'n1', 'n2', all_adults)
    n1_s1, _ = ensure_contact(api, state, 'n1', 's1', all_adults)

    print('5) Mensajes')
    n2_token = child_token(api, state, 'n2')
    s1_token = child_token(api, state, 's1')
    conv_n1_n2 = child_conversation(api, n1_token, n1_n2)
    conv_n1_s1 = child_conversation(api, n1_token, n1_s1)
    fill(api, f'/v1/messaging/conversations/{conv_n1_n2}/messages/',
         [('n1', n1_token), ('n2', n2_token)], 120, 'chat N1↔N2')
    fill(api, f'/v1/messaging/conversations/{conv_n1_s1}/messages/',
         [('n1', n1_token), ('s1', s1_token)], 6, 'chat N1↔S1')
    conv_n1_tutor = api.call('POST', '/v1/messaging/adult-conversations/resolve/',
                             {'adult_id': state['adults']['norte.sec1']['id']}, token=n1_token)['id']
    fill(api, f'/v1/messaging/adult-conversations/{conv_n1_tutor}/messages/',
         [('n1', n1_token), ('norte.sec1', tokens['norte.sec1'])], 4, 'chat N1↔norte.sec1')

    state['conversations'] = {'n1_n2': conv_n1_n2, 'n1_s1': conv_n1_s1, 'n1_norte_sec1': conv_n1_tutor}
    path = save_state(state)
    if api.waited:
        print(f'   (esperé {api.waited}s en total por el límite de pedidos del backend)')
    print(f'Listo. Cuentas, contraseña, PIN e ids en {path}')


if __name__ == '__main__':
    try:
        main()
    except ApiError as error:
        raise SystemExit(f'Falló un pedido a la API: {error}')
