"""Le chiamate al modello, per il kit dell'hackathon.

Lo stesso codice dei Lab 17-21, in un file solo: provider, chiave, nuovi
tentativi, conteggio dei token, e le tool call per gli agenti.

    from kit_llm import configura, chiama, chiama_con_tool, resoconto
    configura("gemini")              # oppure "groq", "ollama"
    print(chiama([{"role": "user", "content": "Ciao"}]))

Su Colab la chiave sta nei segreti (la chiave a sinistra), con il nome
GEMINI_API_KEY o GROQ_API_KEY. In locale, in una variabile d'ambiente con lo
stesso nome. I nomi dei modelli cambiano: se uno non risponde più, controllate
l'elenco con `modelli()`.
"""
import os
import time

CONFIG = {
    "gemini": dict(url="https://generativelanguage.googleapis.com/v1beta/openai/",
                   modello="gemini-flash-lite-latest", segreto="GEMINI_API_KEY"),
    "groq": dict(url="https://api.groq.com/openai/v1",
                 modello="qwen/qwen3.8-27b", segreto="GROQ_API_KEY"),
    "ollama": dict(url="http://localhost:11434/v1",
                   modello="qwen2.5:3b-instruct-q4_K_M", segreto=None),
}

STATO = {"client": None, "provider": None, "modello": None}
CONTA = {"chiamate": 0, "in": 0, "out": 0}


def leggi_chiave(nome):
    """Dai segreti di Colab, oppure dalle variabili d'ambiente."""
    try:
        from google.colab import userdata
        return userdata.get(nome)
    except Exception:
        return os.environ.get(nome)


def configura(provider="gemini", modello=None):
    """Sceglie provider e modello. Senza chiave si ferma e dice quale manca."""
    from openai import OpenAI
    cfg = CONFIG[provider]
    chiave = leggi_chiave(cfg["segreto"]) if cfg["segreto"] else "ollama"
    if not chiave:
        raise RuntimeError(f"manca la chiave {cfg['segreto']}: mettetela nei segreti di Colab")
    STATO.update(client=OpenAI(api_key=chiave, base_url=cfg["url"], timeout=60, max_retries=0),
                 provider=provider, modello=modello or cfg["modello"])
    print("provider:", provider, "| modello:", STATO["modello"])


def modelli():
    """I nomi dei modelli che il provider offre oggi."""
    return sorted(m.id for m in STATO["client"].models.list())


def _crea(messaggi, temperature, tentativi, **altri):
    import openai
    da_riprovare = (openai.RateLimitError, openai.APITimeoutError,
                    openai.APIConnectionError, openai.InternalServerError)
    attesa = 4
    for _ in range(tentativi):
        try:
            r = STATO["client"].chat.completions.create(model=STATO["modello"], messages=messaggi,
                                                        temperature=temperature, **altri)
            CONTA["chiamate"] += 1
            if r.usage:
                CONTA["in"] += r.usage.prompt_tokens
                CONTA["out"] += r.usage.completion_tokens
            return r.choices[0].message
        except da_riprovare as e:
            print(f"   {type(e).__name__} dall'API: riprovo fra {attesa} secondi")
            time.sleep(attesa)
            attesa = min(attesa * 2, 60)
    raise RuntimeError(f"l'API non ha risposto dopo {tentativi} tentativi")


def chiama(messaggi, temperature=0, tentativi=6, **altri):
    """Una chiamata al modello. Restituisce il testo della risposta."""
    return _crea(messaggi, temperature, tentativi, **altri).content or ""


def chiama_con_tool(messaggi, strumenti, temperature=0, tentativi=6):
    """Una chiamata con gli strumenti. Restituisce il messaggio come dizionario.

    Se il modello vuole usare uno strumento, nel dizionario c'è `tool_calls`.
    Il campo in più che mette Gemini (`extra_content`) si tiene: lo rivuole
    indietro nella chiamata successiva.
    """
    m = _crea(messaggi, temperature, tentativi, tools=strumenti)
    d = m.model_dump(exclude_none=True)
    pulito = {"role": "assistant", "content": d.get("content") or ""}
    if d.get("tool_calls"):
        pulito["tool_calls"] = []
        for tc in d["tool_calls"]:
            t = {"id": tc["id"], "type": "function",
                 "function": {"name": tc["function"]["name"],
                              "arguments": tc["function"]["arguments"] or "{}"}}
            if tc.get("extra_content"):
                t["extra_content"] = tc["extra_content"]
            pulito["tool_calls"].append(t)
    return pulito


def resoconto():
    print(f"{CONTA['chiamate']} chiamate, {CONTA['in']} token in entrata, {CONTA['out']} in uscita")
