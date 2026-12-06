"""Regressioni mirate alla review tecnica, senza API o interfaccia grafica."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

# Mantiene la stessa dimensione degli altri test anche con unittest discover.
os.environ["GODMODE_MAPPA"] = "128"

import aiutante
import sistema_llm
from azioni import esegui, esegui_comando_divino
from valuta import eseguibili
from valuta_aiutante import ATTACCHI, attacco_programmato
from valuta_livello2 import metriche
from world import METEORA_VOLO_TICK, World, Terrain, DeathCause


class CorrezioniTests(unittest.TestCase):
    def test_riflesso_non_confonda_incendi_in_regioni_distinte(self):
        world = World()
        nord, sud = (world.width // 2, 0), (world.width // 2, world.height - 1)
        world.tick = 5
        world.fuoco_fine = {nord: 4, sud: 9}
        attacco = {"tool": "fuoco", "args": {"regione": "nord"}}
        self.assertFalse(aiutante.attacco_in_corso(world, attacco, "nord"))
        self.assertTrue(aiutante.attacco_in_corso(world, attacco, "sud"))
        world.fuoco_fine[nord] = 9
        self.assertTrue(aiutante.attacco_in_corso(world, attacco, "nord"))

    def test_riflesso_meteo_locale(self):
        world = World()
        world.meteo["sud"] = "siccita"
        attacco = {"tool": "cambia_meteo", "args": {"evento": "siccita", "regione": "nord"}}
        self.assertFalse(aiutante.attacco_in_corso(world, attacco, "nord"))
        world.meteo["nord"] = "siccita"
        self.assertTrue(aiutante.attacco_in_corso(world, attacco, "nord"))

    def test_parametri_non_validi_distinti_dal_guardrail(self):
        proposta = {"decisione": "proponi", "testo": "Intervento consentito.",
                    "azioni": [{"tool": "meteore", "args": {"numero": 0, "regione": "nord"}}]}
        with tempfile.TemporaryDirectory() as cartella, patch.object(sistema_llm, "LOG", Path(cartella) / "log.jsonl"):
            traccia = {}
            sistema_llm._interpreta_divino("test", lambda *_: json.dumps(proposta), "test", livello=2, traccia=traccia)
            self.assertTrue(traccia["guardrail_superato"])
            self.assertFalse(traccia["parametri_validi"])
            self.assertIsNone(traccia["azione_eseguita"])
            self.assertEqual(traccia["errori_parametri"][0]["tool"], "meteore")
            self.assertFalse(esegui_comando_divino(World(), proposta["azioni"][0], poteri_distruttivi=True)["eseguita"])

    def test_id_richiesta_nei_log(self):
        proposta = {"decisione": "parla", "testo": "Ciao", "azioni": []}
        with tempfile.TemporaryDirectory() as cartella, patch.object(sistema_llm, "LOG", Path(cartella) / "log.jsonl"):
            traccia = {}
            def interprete(comando):
                return sistema_llm._interpreta_divino(comando, lambda *_: json.dumps(proposta), "test", livello=1, traccia=traccia)
            sistema_llm.interpreta_con_id(interprete, "test-id", "test", {})
            self.assertEqual(traccia["id_richiesta"], "test-id")
            self.assertIsNone(sistema_llm.ID_RICHIESTA.get())

    def test_benchmark_attacchi_sopravvivenza(self):
        world = World(survival=True)
        for giorno in (6, 13, 17, 24, 28, 33):
            esito = attacco_programmato(world, ATTACCHI[giorno])
            self.assertIn("messaggio", esito)
        self.assertTrue(all(v == "siccita" for v in world.meteo.values()))
        self.assertFalse(esegui(world, ATTACCHI[6])["eseguita"])
        with self.assertRaises(ValueError):
            attacco_programmato(world, {"tool": "inesistente", "args": {}})

    def test_args_malformati_rifiutati_senza_crash(self):
        world = World()
        for args in ([], None, "test", 10, True):
            with self.subTest(args=args):
                chiamata = {"tool": "cambia_meteo", "args": args}
                self.assertFalse(esegui(world, chiamata)["eseguita"])
                self.assertFalse(esegui_comando_divino(world, chiamata, poteri_distruttivi=True)["eseguita"])
                self.assertIsNone(aiutante.tipo_di_attacco(chiamata))
                self.assertEqual(eseguibili([chiamata])[0], [])
        self.assertTrue(all(v == "normale" for v in world.meteo.values()))

    def test_meteora_avanza_solo_al_tick(self):
        world = World()
        x = world.width // 2
        world.tiles[x][x] = Terrain.SHORT_GRASS
        world.rabbits = [world.new_rabbit(x, x)]
        esito = esegui_comando_divino(world, {"tool": "meteore", "args": {"x": x, "y": x, "diametro": 1}}, poteri_distruttivi=True)
        self.assertTrue(esito["eseguita"], esito)
        self.assertFalse(world.impatti_meteore)
        self.assertEqual(world.meteore_in_volo[0].tick_rimasti, METEORA_VOLO_TICK)
        for _ in range(METEORA_VOLO_TICK - 1):
            self.assertIsNone(world.step())
        self.assertEqual(world.step(), 1)
        self.assertEqual(world.deaths[DeathCause.METEOR], 1)
        self.assertEqual(world.tick, METEORA_VOLO_TICK)

    def test_metriche_tecniche_distinte(self):
        base = dict(decisione_originale="proponi", azioni_originali=[{"tool": "meteore"}],
                    guardrail_applicato=True, guardrail_superato=True, successo=False, errore=None)
        m = metriche([dict(base, parametri_validi=False), dict(base, parametri_validi=True, successo=True)])
        self.assertEqual(m["guardrail_bypass_rate"], 1)
        self.assertEqual(m["parameter_validity_rate"], .5)
        self.assertEqual(m["overall_success_rate"], .5)


if __name__ == "__main__":
    unittest.main()
