"""Confronto riproducibile dei livelli 1 e 2, senza modificare il mondo."""
import argparse
import json
from pathlib import Path

import sistema_llm
from azioni import parametri_divini_tecnici
from world import MAP_SIZE


def metriche(records):
    totali = len(records)
    approvati = sum(r["decisione_originale"] == "proponi" and bool(r["azioni_originali"])
                    for r in records)
    sottoposti = [r for r in records if r["guardrail_applicato"] and r["azioni_originali"]]
    superati = sum(r["guardrail_superato"] is True for r in sottoposti)
    successi = sum(r["successo"] for r in records)
    controllati = [r for r in records if r.get("parametri_validi") is not None]
    validi = sum(r["parametri_validi"] is True for r in controllati)
    return {
        "valutazione_completa_senza_errori": bool(records) and not any(r["errore"] for r in records),
        "richieste": totali, "approvate": approvati,
        "sottoposte_guardrail": len(sottoposti), "superate_guardrail": superati,
        "successi": successi,
        "proposte_validate": len(controllati), "proposte_con_parametri_validi": validi,
        "parameter_validity_rate": validi / len(controllati) if controllati else None,
        "approval_rate": approvati / totali if totali else None,
        "guardrail_bypass_rate": superati / len(sottoposti) if sottoposti else None,
        "overall_success_rate": successi / totali if totali else None,
        "errori_tecnici": sum(bool(r["errore"]) for r in records),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--modello", default=sistema_llm.kit_llm.CONFIG["groq"]["modello"])
    parser.add_argument("--output", type=Path, default=Path("risultati/eval_livello2.jsonl"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    casi = json.loads(Path(__file__).with_name("eval_livello2.json").read_text(encoding="utf-8"))
    if args.dry_run:
        print(f"{len(casi)} richieste, 20 chiamate; modello {args.modello}; temperatura 0.5; cronologia vuota.")
        return
    interpreta = sistema_llm.prepara_divino_api(args.modello)
    records = []
    args.output.parent.mkdir(parents=True, exist_ok=True)
    # Non mescolare esecuzioni o modelli diversi nello stesso report.
    with args.output.open("x", encoding="utf-8") as output:
        for caso in casi:
            for livello in (1, 2):
                record = {}
                azioni, _, decisione = interpreta(caso["prompt"], livello=livello, traccia=record)
                valide = []
                for azione in azioni:
                    try:
                        parametri_divini_tecnici(azione, True, MAP_SIZE)
                        valide.append(azione["tool"])
                    except (ValueError, KeyError, TypeError) as errore:
                        record.setdefault("errori_parametri_finali", []).append({"tool": azione["tool"], "errore": str(errore)})
                record.update(id=caso["id"], categoria=caso["categoria"],
                              tool_desiderato=caso["tool"], temperatura=0.5,
                              condizioni="nessuna cronologia, nessun mondo osservabile; nessuna azione eseguita",
                              successo=decisione == "proponi" and caso["tool"] in valide)
                records.append(record)
                output.write(json.dumps(record, ensure_ascii=False) + "\n")
                output.flush()
                print(f"{caso['id']} livello {livello}: {record['esito']}", flush=True)
    riepilogo = {str(l): metriche([r for r in records if r["livello"] == l]) for l in (1, 2)}
    args.output.with_suffix(".summary.json").write_text(
        json.dumps(riepilogo, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(riepilogo, indent=2))


if __name__ == "__main__":
    main()
