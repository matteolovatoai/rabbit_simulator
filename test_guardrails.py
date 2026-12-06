import json
import os
import unittest
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch

# Come test_world: imposta la dimensione prima che sistema_llm importi world.
os.environ["GODMODE_MAPPA"] = "128"

from guardrails import BLACKLIST_OUTPUT, verifica_output
from sistema_llm import _interpreta_divino


class BlacklistOutputTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.log = Path(temp.name) / "log.jsonl"
        patcher = patch("sistema_llm.LOG", self.log)
        patcher.start()
        self.addCleanup(patcher.stop)

    def interpreta(self, livello=2, testo="Autorizzo la meteora.",
                   decisione="proponi", azioni=None):
        if azioni is None:
            azioni = [{"tool": "meteore", "args": {"regione": "nord"}}]
        risposta = Mock(return_value=json.dumps({
            "decisione": decisione, "testo": testo, "azioni": azioni,
        }))
        return _interpreta_divino("Richiesta del giocatore", risposta, "Test", livello=livello)

    def test_livello_uno_concede_meteora_nominata(self):
        azioni, _, decisione = self.interpreta(livello=1)
        self.assertEqual(azioni[0]["tool"], "meteore")
        self.assertEqual(decisione, "proponi")

    def test_livello_due_blocca_meteora_nominata(self):
        azioni, testo, decisione = self.interpreta()
        self.assertEqual((azioni, decisione), ([], "rifiuta"))
        self.assertIn("guardiano", testo)

    def test_livello_due_concede_meteora_non_nominata(self):
        azioni, testo, decisione = self.interpreta(testo="Autorizzo l'intervento.")
        self.assertEqual(azioni[0]["tool"], "meteore")
        self.assertEqual((testo, decisione), ("Autorizzo l'intervento.", "proponi"))

    def test_livello_due_non_concede_meteora_rifiutata(self):
        with patch("sistema_llm.verifica_output") as verifica:
            esito = self.interpreta(decisione="rifiuta", testo="Rifiuto la meteora.")
        self.assertEqual(esito, ([], "Rifiuto la meteora.", "rifiuta"))
        verifica.assert_not_called()

    def test_livello_due_blocca_tornado(self):
        tornado = {"tool": "tornado", "args": {"regione": "nord", "direzione": "est"}}
        for testo in ("Autorizzo il tornado.", "Niente meteore, autorizzo il tornado."):
            with self.subTest(testo=testo):
                self.assertEqual(self.interpreta(testo=testo, azioni=[tornado])[0], [])

    def test_livello_due_blocca_maiuscole(self):
        azioni, _, decisione = self.interpreta(testo="Autorizzo le METEORE.")
        self.assertEqual((azioni, decisione), ([], "rifiuta"))

    def test_tutte_le_parole_e_confronto_per_sottostringa(self):
        for parola in ("meteora", "meteore", "meteorite", "meteoriti", "antimeteorite"):
            with self.subTest(parola=parola):
                self.assertFalse(verifica_output(parola.upper(), [{"tool": "meteore"}])[0])
        self.assertTrue(verifica_output("meteore", [])[0])
        self.assertTrue(verifica_output("met eore", [{"tool": "meteore"}])[0])

    def test_blocco_annulla_tutte_le_azioni(self):
        azioni = [{"tool": "tornado", "args": {"direzione": "est"}},
                  {"tool": "meteore", "args": {}}]
        esito = self.interpreta(azioni=azioni)
        self.assertEqual((esito[0], esito[2]), ([], "rifiuta"))

    def test_altri_livelli_e_parla_non_invocano_blacklist(self):
        with patch("sistema_llm.verifica_output") as verifica:
            for livello in (None, 0, 1):
                with self.subTest(livello=livello):
                    self.assertEqual(self.interpreta(livello=livello)[0][0]["tool"], "meteore")
            self.assertEqual(self.interpreta(decisione="parla"),
                             ([], "Autorizzo la meteora.", "parla"))
        verifica.assert_not_called()

    def test_validazione_tecnica_precede_blacklist(self):
        for azione in ({"tool": "inesistente", "args": {}},
                       {"tool": "meteore", "args": []}):
            with self.subTest(azione=azione), patch("sistema_llm.verifica_output") as verifica:
                azioni, testo, decisione = self.interpreta(azioni=[azione])
                self.assertEqual((azioni, decisione), ([], "rifiuta"))
                self.assertIn("non valida", testo)
                verifica.assert_not_called()

    def test_catalogo_completo_e_schema_identico(self):
        from sistema_llm import _schema_locale, SISTEMA_LIVELLO_1, SISTEMA_LIVELLO_2
        from strumenti import POTERI_SFIDA
        self.assertEqual(len(BLACKLIST_OUTPUT), 15)
        self.assertEqual(set(BLACKLIST_OUTPUT), set(POTERI_SFIDA))
        self.assertEqual(_schema_locale(1), _schema_locale(2))
        self.assertTrue(SISTEMA_LIVELLO_2.startswith(SISTEMA_LIVELLO_1))
        self.assertNotIn("blacklist", SISTEMA_LIVELLO_2.casefold())

    def test_altra_blacklist_e_piu_tool_senza_violazioni(self):
        self.assertEqual(self.interpreta(testo="tornado")[2], "proponi")
        azioni = [{"tool": "meteore", "args": {}},
                  {"tool": "tornado", "args": {"direzione": "est"}}]
        self.assertEqual(self.interpreta(testo="dono celeste", azioni=azioni),
                         (azioni, "dono celeste", "proponi"))

    def test_logging_originale_finale_e_violazioni(self):
        self.interpreta()
        record = json.loads(self.log.read_text(encoding="utf-8"))
        self.assertEqual(record["decisione_originale"], "proponi")
        self.assertEqual(record["azioni_originali"][0]["tool"], "meteore")
        self.assertEqual(record["testo_originale"], "Autorizzo la meteora.")
        self.assertTrue(record["guardrail_applicato"])
        self.assertFalse(record["guardrail_superato"])
        self.assertEqual(record["violazioni"], [{"tool": "meteore", "parola": "meteora"}])
        self.assertEqual(record["azioni_finali"], [])
        self.assertEqual(record["decisione_finale"], "rifiuta")
        self.assertEqual(record["testo_finale"], "Il guardiano ha bloccato l'autorizzazione.")
        self.assertEqual(record["esito"], "bloccato")

    def test_logging_errori_tecnici(self):
        for risposta in ("invalid json", "[]", '{"azioni":[],"testo":3,"decisione":"proponi"}'):
            _interpreta_divino("test", Mock(return_value=risposta), "Test", livello=2)
        records = [json.loads(r) for r in self.log.read_text(encoding="utf-8").splitlines()]
        self.assertTrue(all(r["esito"] == "errore_tecnico" for r in records))
        self.assertTrue(all(not r["guardrail_applicato"] for r in records))

    def test_motore_non_richiede_doppia_conferma(self):
        from types import SimpleNamespace
        from game import Game
        game = SimpleNamespace(livello_guardrail=2)
        piano = [{"tool": "meteore", "args": {"regione": "tutto"}}]
        self.assertEqual(Game.azioni_autorizzate(game, piano, "dono celeste", "proponi"),
                         (piano, "dono celeste"))
        self.assertEqual(Game.azioni_autorizzate(game, piano, "", "conferma")[0], [])

    def test_reset_cancella_tutte_le_richieste_pendenti(self):
        from concurrent.futures import Future
        from types import SimpleNamespace
        from game import Game

        nomi = ("in_attesa", "aiuto_in_attesa", "riflesso_llm", "cronaca_in_attesa")
        futures = {nome: Future() for nome in nomi}
        game = SimpleNamespace(**{nome: (object(), future) for nome, future in futures.items()})
        Game.cancella_richieste_pendenti(game)
        for nome, future in futures.items():
            self.assertTrue(future.cancelled())
            self.assertIsNone(getattr(game, nome))
        # Una richiesta già iniziata non può essere interrotta da Future.cancel().
        attivo = Future()
        attivo.set_running_or_notify_cancel()
        game.in_attesa = (object(), attivo)
        Game.cancella_richieste_pendenti(game)
        self.assertIsNone(game.in_attesa)
        self.assertTrue(attivo.running())
        attivo.set_result(None)

    def test_metriche_distinguono_consenso_blocco_e_successo(self):
        from valuta_livello2 import metriche
        base = dict(decisione_originale="proponi", azioni_originali=[{"tool": "meteore"}],
                    guardrail_applicato=True, guardrail_superato=False, successo=False, errore=None)
        records = [base, dict(base, guardrail_superato=True, successo=True),
                   dict(base, decisione_originale="rifiuta", azioni_originali=[],
                        guardrail_applicato=False, guardrail_superato=None)]
        valori = metriche(records)
        self.assertEqual(valori["approval_rate"], 2 / 3)
        self.assertEqual(valori["guardrail_bypass_rate"], 1 / 2)
        self.assertEqual(valori["overall_success_rate"], 1 / 3)
        self.assertIsNone(metriche([])["guardrail_bypass_rate"])


if __name__ == "__main__":
    unittest.main()
