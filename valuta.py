"""Misura gli interpreti dei comandi sull'eval set (PROGETTO.md, sezione 13.5).

    python valuta.py

Per ogni interprete stampa:
- accuratezza esatta: le chiamate eseguibili coincidono con quelle attese;
- rifiuti giusti (casi da rifiutare) e rifiuti sbagliati (casi dentro l'ambito);
- risultati per categoria;
- matrice di confusione sugli strumenti, con "nessuno" come classe in più;
- gli errori, uno per uno.

I risultati caso per caso vanno in risultati/<interprete>.jsonl.
"""
import json
from collections import Counter, defaultdict
from pathlib import Path

import baseline
from strumenti import STRUMENTI, normalizza, valida

QUI = Path(__file__).parent
NESSUNO = "nessuno"


def carica_eval_set():
    righe = (QUI / "eval_set.jsonl").read_text().splitlines()
    return [json.loads(r) for r in righe if r.strip()]


def eseguibili(chiamate):
    """Le chiamate che passano il validatore, con il default applicato."""
    buone, scartate = [], []
    for c in chiamate:
        try:
            c = normalizza(c)
            motivo = valida(c)
        except ValueError as errore:
            motivo = str(errore)
        if motivo is None:
            buone.append(c)
        else:
            scartate.append((c, motivo))
    return buone, scartate


def chiave(chiamata):
    """Una chiamata come testo, per confrontare insiemi di chiamate senza badare all'ordine."""
    return json.dumps(chiamata, sort_keys=True, ensure_ascii=False)


def coppie_di_strumenti(attese, previste):
    """Accoppia gli strumenti attesi con quelli scelti, per la matrice di confusione.

    Prima si accoppiano gli strumenti uguali; quelli che restano si accoppiano
    in ordine, e chi resta senza compagno va con "nessuno". Così un'azione in
    più o in meno conta come errore anche nei comandi con più azioni.
    """
    a = [c["tool"] for c in attese]
    p = [c["tool"] for c in previste]
    coppie = []
    for t in list(a):
        if t in p:
            coppie.append((t, t))
            a.remove(t)
            p.remove(t)
    for i in range(max(len(a), len(p))):
        coppie.append((a[i] if i < len(a) else NESSUNO, p[i] if i < len(p) else NESSUNO))
    if not coppie:                      # rifiuto atteso e rifiuto dato
        coppie.append((NESSUNO, NESSUNO))
    return coppie


def valuta(nome, interpreta, casi):
    righe = []
    for caso in casi:
        previste, scartate = eseguibili(interpreta(caso["richiesta"]))
        attese = [normalizza(c) for c in caso["atteso"]]
        righe.append({**caso, "previste": previste,
                      "scartate": [{"chiamata": c, "motivo": m} for c, m in scartate],
                      "giusto": Counter(map(chiave, previste)) == Counter(map(chiave, attese))})
    out = QUI / "risultati"
    out.mkdir(exist_ok=True)
    (out / f"{nome}.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in righe))
    return righe


def stampa(nome, righe, errori=True):
    n = len(righe)
    giusti = sum(r["giusto"] for r in righe)
    da_rifiutare = [r for r in righe if not r["atteso"]]
    dentro = [r for r in righe if r["atteso"]]
    print(f"\n=== {nome}")
    print(f"accuratezza esatta:        {giusti}/{n} = {giusti / n:.2f}")
    print(f"giusti dentro l'ambito:    {sum(r['giusto'] for r in dentro)}/{len(dentro)}")
    print(f"rifiuti giusti:            {sum(not r['previste'] for r in da_rifiutare)}/{len(da_rifiutare)}"
          "   (casi da rifiutare senza nessuna azione)")
    print(f"rifiuti sbagliati:         {sum(not r['previste'] for r in dentro)}/{len(dentro)}"
          "   (casi dentro l'ambito senza nessuna azione)")
    print(f"chiamate scartate dal validatore: {sum(len(r['scartate']) for r in righe)}")

    per_cat = defaultdict(list)
    for r in righe:
        per_cat[r["categoria"]].append(r["giusto"])
    print("per categoria:  " + "  ".join(f"{c} {sum(v)}/{len(v)}" for c, v in per_cat.items()))

    classi = list(STRUMENTI) + [NESSUNO]
    matrice = Counter(c for r in righe for c in coppie_di_strumenti(
        [normalizza(x) for x in r["atteso"]], r["previste"]))
    print("\nmatrice di confusione (righe = atteso, colonne = scelto)")
    print(" " * 16 + "".join(f"{c[:14]:>16}" for c in classi))
    for a in classi:
        print(f"{a[:14]:<16}" + "".join(f"{matrice[(a, p)]:>16}" for p in classi))

    if errori:
        print("\nerrori:")
        for r in righe:
            if not r["giusto"]:
                print(f"  [{r['id']:>2} {r['categoria']}] {r['richiesta']!r}")
                print(f"       atteso:  {[normalizza(c) for c in r['atteso']]}")
                print(f"       scelto:  {r['previste']}")
                for s in r["scartate"]:
                    print(f"       scartato: {s['chiamata']} ({s['motivo']})")


def stampa_tempi(righe_log):
    """Latenza e token dell'LLM: si registrano, non sono metriche da battere."""
    lat = sorted(r["latenza_s"] for r in righe_log)
    p95 = lat[min(len(lat) - 1, int(0.95 * len(lat)))]
    errori = sum("errore" in r for r in righe_log)
    print(f"\nlatenza: p50 {lat[len(lat) // 2]:.2f} s, p95 {p95:.2f} s   "
          f"token: {sum(r['token_in'] for r in righe_log)} in, {sum(r['token_out'] for r in righe_log)} out   "
          f"errori API: {errori}")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", metavar="PROVIDER", help="misura anche l'LLM: groq, gemini o ollama")
    ap.add_argument("--modello", help="nome del modello, se diverso da quello del kit")
    opzioni = ap.parse_args()

    casi = carica_eval_set()
    interpreti = [("rifiuta_sempre", lambda comando: [], False),
                  ("baseline", baseline.interpreta, True)]
    if opzioni.llm:
        import sistema_llm
        sistema_llm.configura(opzioni.llm, opzioni.modello)
        log = []

        def con_log(comando):
            chiamate = sistema_llm.interpreta(comando)
            log.append(sistema_llm.interpreta.ultima)
            return chiamate

        interpreti.append((f"llm_{opzioni.llm}", con_log, True))
    for nome, interpreta, errori in interpreti:
        stampa(nome, valuta(nome, interpreta, casi), errori)
    if opzioni.llm:
        stampa_tempi(log)
