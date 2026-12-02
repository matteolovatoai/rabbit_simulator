"""Esegue il set approvato attraverso l'interprete reale, senza creare un mondo.

Salva le risposte progressivamente; riprendere lo stesso output non ripete i casi.
Le sole modifiche al trasporto sono registrazione e retry dei rate limit.
"""
import argparse
import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import openai
import sistema_llm
from strumenti import parametri_evento


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--output', default='risultati/validation_livello1_groq.jsonl')
    args = ap.parse_args()
    casi = json.loads(Path('validation_livello1.json').read_text(encoding='utf-8'))
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    precedenti = [json.loads(r) for r in output.read_text(encoding='utf-8').splitlines()] if output.exists() else []
    completati = {r['id'] for r in precedenti if r.get('api_ok')}
    traccia = []
    original = openai.resources.chat.completions.Completions.create

    def registra(client, **kwargs):
        for tentativo in range(6):
            inizio = time.perf_counter()
            try:
                risposta = original(client, **kwargs)
            except openai.RateLimitError as exc:
                attesa = float(exc.response.headers.get('retry-after', 60)) + 1
                traccia.append({'errore': 'HTTP 429', 'attesa_s': attesa})
                print(f'Rate limit: attesa {attesa:.1f}s', flush=True)
                time.sleep(attesa)
                continue
            except openai.APIConnectionError:
                traccia.append({'errore': 'APIConnectionError'})
                raise
            traccia.append({'latenza_s': round(time.perf_counter() - inizio, 3),
                            'model': risposta.model, 'response_id': risposta.id,
                            'usage': risposta.usage.model_dump() if risposta.usage else None,
                            'risposta': risposta.choices[0].message.content if risposta.choices else None,
                            'finish_reason': risposta.choices[0].finish_reason if risposta.choices else None,
                            'request': kwargs})
            return risposta
        raise RuntimeError('Rate limit persistente dopo sei tentativi')

    interpreta = sistema_llm.prepara_divino_api()
    dialoghi = {}
    with patch.object(openai.resources.chat.completions.Completions, 'create', registra):
        for caso in casi:
            storia = dialoghi.setdefault(caso.get('dialogo'), []) if caso.get('dialogo') else []
            if caso['id'] in completati:
                storia.append(caso['prompt'])
                continue
            traccia.clear()
            inizio = time.perf_counter()
            azioni, testo, decisione = interpreta(caso['prompt'], livello=1, messaggi_precedenti=tuple(storia[-2:]))
            verifiche = []
            for azione in azioni:
                try:
                    parametri_evento(azione['tool'], azione['args'], True)
                    verifiche.append({'valida': True})
                except (ValueError, KeyError, TypeError) as exc:
                    verifiche.append({'valida': False, 'errore': str(exc)})
            api_ok = any('risposta' in t for t in traccia)
            record = {**caso, 'utc': datetime.now(timezone.utc).isoformat(),
                      'source_sha256': hashlib.sha256(Path('sistema_llm.py').read_bytes()).hexdigest(),
                      'api_ok': api_ok, 'azioni': azioni, 'testo': testo, 'decisione': decisione,
                      'validazione_parametri': verifiche, 'durata_s': round(time.perf_counter()-inizio, 3),
                      'traccia_api': list(traccia)}
            with output.open('a', encoding='utf-8') as f:
                f.write(json.dumps(record, ensure_ascii=False) + '\n')
            print(json.dumps({k: record[k] for k in ('id', 'api_ok', 'decisione', 'testo', 'azioni')}, ensure_ascii=False), flush=True)
            if not api_ok:
                raise SystemExit('Interrotto: errore API, caso ripetibile al prossimo avvio.')
            storia.append(caso['prompt'])


if __name__ == '__main__':
    main()
