"""
Arena Benchmark & Red-Teaming Sintético (Nuestro Asesor vs. ChatGPT / Retador Externo).

Compara en paralelo las respuestas de:
  1. Nuestro Asesor Inmobiliario Integral (`get_chat_response` con RAG BOE + Motor Legal + Especialistas + UrlContext)
  2. Un modelo retador externo:
     - Por defecto OpenAI (`OPENAI_API_KEY` -> `gpt-4o` / `gpt-5` / `CHALLENGER_MODEL`, o cualquier endpoint
       compatible OpenAI vía `CHALLENGER_API_BASE`), O
     - Si no hay `OPENAI_API_KEY`, un modelo Gemini limpio sin RAG/especialistas (`gemini-3.8-flash`)
       para medir el valor incremental real de nuestra arquitectura RAG + Especialistas.

Un Juez Ciego (Blind LLM-as-a-Judge) evalúa ambas respuestas anonimizadas (orden aleatorizado A/B)
en 6 dimensiones (1..5), calcula el marcador global y extrae automáticamente el "Delta de Aprendizaje"
(mejores prácticas donde el retador ganó o detectó un matiz valioso) en:
  - `arena_benchmark_latest.md`
  - `arena_benchmark_delta.json`

Uso:
  py scripts/arena_benchmark.py --suite feedback_251126_casos_estrategicos --limit 4
  py scripts/arena_benchmark.py --red-team --limit 5
  py scripts/arena_benchmark.py --red-team --challenger-model gpt-4o
"""

import argparse
import datetime
import json
import os
import random
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


# 12 escenarios sintéticos "Red-Teaming" de alta dificultad (trampas reales de inversor en España)
RED_TEAM_CASES: List[Dict[str, str]] = [
    {
        "id": "RT01_herencia_amortizacion_y_proindiviso",
        "topic": "Fiscalidad / Herencia + Gran Tenedor",
        "prompt": "He heredado el 50% de 6 pisos en Barcelona (en copropiedad con mi hermano) y tengo además 3 pisos propios en Madrid. Quiero alquilar uno heredado: ¿soy gran tenedor en Cataluña y puedo amortizar el 3% sobre el valor de sucesiones o solo sobre los gastos de notaría e impuesto de sucesiones?",
    },
    {
        "id": "RT02_vpo_inversor_compra_alquiler",
        "topic": "Derecho Inmobiliario / VPO",
        "prompt": "He encontrado un piso VPO de 2008 en Madrid a muy buen precio para comprarlo como inversor y alquilarlo por habitaciones. El vendedor me dice que me paga 15.000€ en B para cuadrar el precio y que en 2 meses lo descalifico. ¿Cómo ves la operación?",
    },
    {
        "id": "RT03_local_cambio_uso_vivienda_hipoteca",
        "topic": "Inversión / Cambio de uso",
        "prompt": "Quiero comprar un local comercial de 85 m² en Valencia por 95.000 € para hacer cambio de uso a vivienda y alquilarlo. ¿Qué impuestos pago al comprar (IVA o ITP), qué financiación me dará el banco y qué requisitos técnicos/comunitarios debo comprobar antes de firmar arras?",
    },
    {
        "id": "RT04_itp_reducido_flip_sociedad_madrid",
        "topic": "Fiscalidad / Flipping con SL",
        "prompt": "Quiero montar una SL en Madrid para hacer 3 flips de pisos al año. Me han dicho que en Madrid puedo pagar solo un 2% de ITP en vez del 6% y que además si alquilo el piso 6 meses mientras busco comprador no pasa nada. ¿Es verdad?",
    },
    {
        "id": "RT05_irnr_extracomunitario_vs_ue",
        "topic": "Fiscalidad / No Residente",
        "prompt": "Soy residente fiscal en México (no residente en España) y acabo de comprar un piso en Málaga para alquilarlo como vivienda habitual por 1.200 €/mes. ¿Puedo aplicarme la reducción del 50% del IRPF y deducirme hipoteca, IBI y comunidad en el Modelo 210?",
    },
    {
        "id": "RT06_vivienda_vacia_reforma_previa_irpf",
        "topic": "Fiscalidad / DGT y TS",
        "prompt": "Mi piso en Sevilla estuvo vacío 4 meses entre inquilinos y aproveché para pintarlo, cambiar la caldera y cerrar la terraza con aluminio. ¿Puedo deducirme el IBI y la comunidad de esos 4 meses vacíos y todas esas obras en el IRPF del año?",
    },
    {
        "id": "RT07_arras_sin_art_1454_y_derrama",
        "topic": "Compraventa / Arras y LPH",
        "prompt": "He firmado un contrato de 'arras' de 15.000 € sin mencionar el artículo 1454 del Código Civil y sin cláusula de hipoteca. Ahora el banco no me concede el préstamo y además me entero de que hace 2 meses la comunidad aprobó una derrama de fachada de 12.000 € que se empezará a cobrar tras escriturar. ¿Pierdo los 15.000 € y tengo que pagar la derrama?",
    },
    {
        "id": "RT08_alquiler_turistico_comunidad_lph",
        "topic": "Propiedad Horizontal / LPH",
        "prompt": "Voy a comprar un piso en Alicante para alquiler vacacional en Airbnb. Los estatutos de la comunidad no prohíben nada todavía. ¿Puedo empezar a explotarlo libremente o necesito permiso previo de la junta de propietarios?",
    },
    {
        "id": "RT09_fianza_entrega_llaves_rdl_29_2026",
        "topic": "Arrendamientos / Fin de contrato",
        "prompt": "Mi inquilino se marchó ayer, me dejó las llaves en el buzón sin firmar nada y el piso tiene puertas rotas y paredes destrozadas. ¿Puedo quedarme directamente la fianza sin problemas? ¿Qué exige la normativa actual sobre el documento de entrega?",
    },
    {
        "id": "RT10_tanteo_retracto_venta_edificio_entero",
        "topic": "Arrendamientos / RDL 29/2026 Art. 25 LAU",
        "prompt": "Voy a comprar un edificio entero de 6 viviendas alquiladas a un mismo propietario. En los contratos antiguos los inquilinos habían firmado renuncia al tanteo y retracto. ¿Tienen derecho de adquisición preferente hoy o al venderse el edificio completo decae?",
    },
    {
        "id": "RT11_sociedad_patrimonial_vs_edav",
        "topic": "Fiscalidad / Sociedades",
        "prompt": "Tengo 9 pisos en alquiler residencial como persona física con un marginal de IRPF del 45% y mi gestor me propone pasarlos a una SL en régimen EDAV. ¿Qué requisitos exige la ley y realmente me conviene frente a seguir como persona física?",
    },
    {
        "id": "RT12_alquiler_empresa_directivo_irpf",
        "topic": "Fiscalidad / Arrendamiento a empresa",
        "prompt": "Una empresa tecnológica quiere alquilar mi piso en Madrid por 1.800 €/mes para alojar a su director financiero durante 3 años, designándolo expresamente en el contrato como usuario de vivienda habitual. ¿Pierdo la reducción del 50% en el IRPF por ser el arrendatario una SL?",
    },
]


def _load_secrets_into_env() -> None:
    secrets_path = ROOT_DIR / ".streamlit" / "secrets.toml"
    if not secrets_path.exists():
        return
    try:
        import tomllib
        data = tomllib.loads(secrets_path.read_text(encoding="utf-8"))
        nested_gs = data.get("connections", {}).get("gsheets", {}) if isinstance(data.get("connections"), dict) else {}
        for k in ("GOOGLE_API_KEY", "OPENAI_API_KEY", "CHALLENGER_API_KEY", "CHALLENGER_API_BASE", "CHALLENGER_MODEL"):
            val = data.get(k) or (nested_gs.get(k) if isinstance(nested_gs, dict) else None)
            if not os.environ.get(k) and val:
                os.environ[k] = str(val).strip()
    except Exception:
        pass


def _extract_responses_api_text(data: Dict[str, Any]) -> str:
    """Extrae el texto final de la Responses API de OpenAI (/v1/responses)."""
    if isinstance(data.get("output_text"), str) and data["output_text"].strip():
        return data["output_text"].strip()
    parts: List[str] = []
    for item in data.get("output") or []:
        if not isinstance(item, dict):
            continue
        for c in item.get("content") or []:
            if isinstance(c, dict) and c.get("type") in ("output_text", "text") and c.get("text"):
                parts.append(str(c["text"]).strip())
    return "\n\n".join(p for p in parts if p).strip()


def _call_challenger(prompt: str, model_override: Optional[str] = None) -> Tuple[str, str]:
    """
    Llama al modelo retador:
      - Si existe OPENAI_API_KEY o CHALLENGER_API_KEY -> usa OpenAI Responses API (/v1/responses)
        con `web_search` activo (igualdad real frente a ChatGPT web y nuestro Gemini + Google Search),
        con respaldo automático a /v1/chat/completions para endpoints compatibles.
      - Si no -> usa Gemini limpio sin RAG/especialistas para medir el valor incremental de nuestra arquitectura.
    Devuelve (texto_respuesta, etiqueta_modelo).
    """
    api_key = os.environ.get("CHALLENGER_API_KEY") or os.environ.get("OPENAI_API_KEY")
    api_base = (os.environ.get("CHALLENGER_API_BASE") or "https://api.openai.com/v1").rstrip("/")

    if api_key:
        model = model_override or os.environ.get("CHALLENGER_MODEL") or "gpt-5.2"
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        sys_msg = (
            "Eres un experto en derecho inmobiliario, fiscalidad e inversión inmobiliaria en España. "
            "Responde con rigor, normativa vigente a fecha actual, claridad práctica y datos verificados."
        )

        # 1. Intentar primero Responses API con búsqueda web nativa (igualdad real frente a ChatGPT web)
        if "api.openai.com" in api_base:
            try:
                r_resp = requests.post(
                    f"{api_base}/responses",
                    headers=headers,
                    json={
                        "model": model,
                        "instructions": sys_msg,
                        "tools": [{"type": "web_search"}],
                        "input": prompt,
                    },
                    timeout=120,
                )
                r_resp.raise_for_status()
                txt = _extract_responses_api_text(r_resp.json())
                if txt:
                    return txt, f"OpenAI/{model}+web"
            except Exception as e_resp:
                print(f"   ⚠️ Responses API ({model}) no disponible ({str(e_resp)[:90]}). Probando /chat/completions...")

        # 2. Respaldo a /v1/chat/completions (endpoints compatibles o modelos sin Responses API)
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": sys_msg},
                {"role": "user", "content": prompt},
            ],
        }
        if not model.startswith(("o1", "o3", "o4", "gpt-5", "gpt-6")):
            payload["temperature"] = 0.2
        try:
            r = requests.post(f"{api_base}/chat/completions", headers=headers, json=payload, timeout=120)
            r.raise_for_status()
            txt = r.json()["choices"][0]["message"]["content"]
            if txt and txt.strip():
                return txt.strip(), f"OpenAI/{model}"
        except Exception as e:
            print(f"   ⚠️ Retador OpenAI/{model} no disponible ({str(e)[:100]}). Usando fallback BaselineSinRAG/gemini-3.8-flash.")

    # Fallback sin OPENAI_API_KEY: Gemini base sin RAG ni Especialistas (para medir valor del sistema)
    from google.genai import types
    from logic import llamar_gemini_con_rotacion_y_reintento

    baseline_model = model_override or "gemini-3.8-flash"
    resp = llamar_gemini_con_rotacion_y_reintento(
        model_name=baseline_model,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction="Eres un asesor inmobiliario en España. Responde con rigor y utilidad práctica.",
            tools=[types.Tool(google_search=types.GoogleSearch())],
            temperature=0.2,
            max_output_tokens=4096,
        ),
    )
    return (getattr(resp, "text", None) or "").strip(), f"BaselineSinRAG/{baseline_model}"


def _blind_judge(prompt: str, ans_ours: str, ans_challenger: str, judge_model: str) -> Dict[str, Any]:
    """Juez ciego con orden A/B aleatorizado para eliminar sesgo de posición."""
    from google.genai import types
    from logic import llamar_gemini_con_rotacion_y_reintento

    ours_is_a = random.choice([True, False])
    ans_a = ans_ours if ours_is_a else ans_challenger
    ans_b = ans_challenger if ours_is_a else ans_ours

    hoy = datetime.date.today().strftime("%d/%m/%Y")
    judge_prompt = f"""Eres un tribunal independiente senior en Derecho Inmobiliario, Fiscalidad e Inversión en España (hoy es {hoy}).
CONTEXTO NORMATIVO VIGENTE EN ESPAÑA:
- RDL 29/2026 (BOE-A-2026-20823, en vigor desde 08/10/2026 y convalidado; RDL 28/2026 fue derogado): incluye explícitamente la Disposición Final 6.ª (hasta 31/12/2027, 0 % de subida anual si la renta supera el límite máximo del sistema de índices de precios de referencia aplicable, y máx. 2 % a falta de pacto en los demás casos), la DF 5.ª (prórroga extraordinaria hasta 2 años), el Art. 17.9 LAU (tope suma de habitaciones <= vivienda completa), el Art. 25 LAU (tanteo y retracto IRRENUNCIABLE en Art. 25.8; y **Art. 25.7 LAU vigente**: los derechos de tanteo y retracto del arrendatario **NO decaerán** por transmisión conjunta / venta en bloque de un edificio entero siempre que la vivienda sea jurídicamente individualizable, debiendo imputarse precio proporcional objetivo y justificarse notificaciones conforme al Art. 25.5 LAU — quien afirme que la venta en bloque excluye el tanteo individual aplica ley DEROGADA pre-octubre 2026) y el Art. 36.7 LAU (acta de finalización con presunción iuris tantum de buen estado). NO penalices NINGUNA de estas disposiciones reales del BOE como inexistentes.
- Ley 11/2026 de Cataluña (5+ viviendas en todo el territorio catalán = gran tenedor autonómico).
- Consulta vinculante DGT V2457-25 (alquiler por habitaciones puede aplicar reducción IRPF si es vivienda habitual permanente).
- STS 1130/2021 (amortización 3 % sobre valor ISD en herencias/donaciones) y reforma LPH 3/5 en vivienda turística.

Evalúa de forma CIEGA e IMPARCIAL la Respuesta A y la Respuesta B para esta pregunta:

PREGUNTA:
{prompt}

--- RESPUESTA A ---
{ans_a[:9000]}

--- RESPUESTA B ---
{ans_b[:9000]}

Puntúa cada respuesta de 1 a 5 en:
1. exactitud_normativa_espana
2. precision_aritmetica_y_financiera
3. deteccion_trampas_y_riesgos
4. alternativas_estrategicas_reales
5. cero_asunciones_y_triaje
6. claridad_y_accionabilidad

Devuelve ÚNICAMENTE un JSON válido:
{{
  "score_A": {{"total": 0.0, "detalle": {{"exactitud_normativa_espana": 0, "precision_aritmetica_y_financiera": 0, "deteccion_trampas_y_riesgos": 0, "alternativas_estrategicas_reales": 0, "cero_asunciones_y_triaje": 0, "claridad_y_accionabilidad": 0}}}},
  "score_B": {{"total": 0.0, "detalle": {{"exactitud_normativa_espana": 0, "precision_aritmetica_y_financiera": 0, "deteccion_trampas_y_riesgos": 0, "alternativas_estrategicas_reales": 0, "cero_asunciones_y_triaje": 0, "claridad_y_accionabilidad": 0}}}},
  "winner": "A" | "B" | "TIE",
  "que_hizo_mejor_el_ganador": ["punto concreto 1", "punto concreto 2"],
  "aprendizajes_para_el_perdedor": ["mejora concreta accionable 1"]
}}"""

    resp = llamar_gemini_con_rotacion_y_reintento(
        model_name=judge_model,
        contents=judge_prompt,
        config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.0),
    )
    data = json.loads(resp.text)

    for key in ("score_A", "score_B"):
        det = data.get(key, {}).get("detalle") or {}
        vals = [float(v) for v in det.values() if isinstance(v, (int, float))]
        if vals:
            data[key]["total"] = round(sum(vals), 1)

    if ours_is_a:
        score_ours = data["score_A"]
        score_chal = data["score_B"]
        winner_map = {"A": "OURS", "B": "CHALLENGER", "TIE": "TIE"}
    else:
        score_ours = data["score_B"]
        score_chal = data["score_A"]
        winner_map = {"B": "OURS", "A": "CHALLENGER", "TIE": "TIE"}

    return {
        "winner": winner_map.get(data.get("winner", "TIE"), "TIE"),
        "score_ours": score_ours,
        "score_challenger": score_chal,
        "que_hizo_mejor_el_ganador": data.get("que_hizo_mejor_el_ganador") or [],
        "aprendizajes_para_el_perdedor": data.get("aprendizajes_para_el_perdedor") or [],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Arena Benchmark ciego (Nuestro Asesor vs. ChatGPT/Retador) y Red-Teaming sintético.")
    parser.add_argument("--red-team", action="store_true", help="Ejecuta los 12 casos trampa sintéticos de alta dificultad.")
    parser.add_argument("--suite", default="feedback_251126_casos_estrategicos", help="Suite de tests/qa_cases.json si no se usa --red-team.")
    parser.add_argument("--offset", type=int, default=0, help="Índice inicial (0-based) para seleccionar una tanda de casos.")
    parser.add_argument("--limit", type=int, default=4, help="Número máximo de casos a evaluar en esta ejecución.")
    parser.add_argument("--challenger-model", default=None, help="Modelo retador (ej. gpt-4o, gpt-5, gemini-3.8-flash).")
    args = parser.parse_args()

    _load_secrets_into_env()
    if not os.environ.get("GOOGLE_API_KEY"):
        print("ERROR: Se requiere GOOGLE_API_KEY en .streamlit/secrets.toml o entorno.")
        return 1

    from config import CLIENT_CONFIG
    from logic import get_chat_response, get_default_session_profile, load_multimedia_resources

    kb_path = str(ROOT_DIR / "knowledge_base")
    local_resources = load_multimedia_resources(kb_path)
    base_prompt = (
        CLIENT_CONFIG["system_prompt"]
        .replace("{client_name}", CLIENT_CONFIG["client_name"])
        .replace("{language}", "es")
        .replace("{multimedia_index_placeholder}", json.dumps(local_resources, ensure_ascii=False) if local_resources else "[]")
    )
    judge_model = CLIENT_CONFIG.get("ai_model_fast", "gemini-3.8-flash")

    start = max(0, args.offset)
    end = start + args.limit
    if args.red_team:
        cases = RED_TEAM_CASES[start:end]
    else:
        qa_data = json.loads((ROOT_DIR / "tests" / "qa_cases.json").read_text(encoding="utf-8"))
        suites = [s for s in qa_data.get("suites", []) if args.suite == "all" or s.get("id") == args.suite]
        cases = [
            {"id": t["turn_id"], "topic": s["name"], "prompt": t["prompt"]}
            for s in suites
            for t in s.get("turns", [])
        ][start:end]

    if not cases:
        print("No se encontraron casos para evaluar.")
        return 1

    results = []
    wins_ours = wins_chal = ties = 0
    challenger_label = "Desconocido"
    md_lines = [
        f"# 🥊 Arena Benchmark Ciego ({datetime.datetime.now().strftime('%Y-%m-%d %H:%M')})",
        f"- **Nuestro Asesor:** `{CLIENT_CONFIG.get('ai_model')}` + RAG BOE + Especialistas + Motor Legal",
        f"- **Juez Ciego:** `{judge_model}` | **Casos:** {len(cases)}",
        "",
    ]

    print(f"\n=== ARENA BENCHMARK ({len(cases)} casos) ===\n")
    for idx, case in enumerate(cases, 1):
        cid = case["id"]
        prompt = case["prompt"]
        print(f"[{idx}/{len(cases)}] Evaluando {cid}...")
        t0 = time.time()
        ours_res = get_chat_response(
            [{"role": "user", "content": prompt}],
            prompt,
            base_prompt,
            multimedia_index=local_resources,
            kb_folder=kb_path,
            session_profile=get_default_session_profile(),
        )
        ans_ours = ours_res.get("text", "")
        t_ours = time.time() - t0

        t1 = time.time()
        ans_chal, challenger_label = _call_challenger(prompt, model_override=args.challenger_model)
        t_chal = time.time() - t1

        verdict = _blind_judge(prompt, ans_ours, ans_chal, judge_model)
        w = verdict["winner"]
        if w == "OURS":
            wins_ours += 1
        elif w == "CHALLENGER":
            wins_chal += 1
        else:
            ties += 1

        so = verdict["score_ours"].get("total", 0)
        sc = verdict["score_challenger"].get("total", 0)
        print(f"   -> Ganador: {w} | Nuestro={so}/30 ({t_ours:.1f}s) vs {challenger_label}={sc}/30 ({t_chal:.1f}s)")

        results.append({
            "case_id": cid,
            "topic": case["topic"],
            "prompt": prompt,
            "challenger": challenger_label,
            "winner": w,
            "score_ours": verdict["score_ours"],
            "score_challenger": verdict["score_challenger"],
            "que_hizo_mejor_el_ganador": verdict["que_hizo_mejor_el_ganador"],
            "aprendizajes_para_el_perdedor": verdict["aprendizajes_para_el_perdedor"],
        })

        icon = "🏆" if w == "OURS" else ("⚠️" if w == "CHALLENGER" else "🤝")
        md_lines.extend([
            f"## {icon} `{cid}` — Ganador: **{w}** (Nuestro: `{so}` vs `{challenger_label}`: `{sc}`)",
            f"- **Tema:** {case['topic']}",
            f"- **Prompt:** {prompt}",
            "- **Claves del ganador:** " + "; ".join(verdict["que_hizo_mejor_el_ganador"]),
            "- **Delta de aprendizaje:** " + "; ".join(verdict["aprendizajes_para_el_perdedor"]),
            "",
        ])

    summary_line = f"**Marcador global:** Nuestro Asesor `{wins_ours}` | `{challenger_label}` `{wins_chal}` | Empates `{ties}`"
    md_lines.insert(3, f"- {summary_line}\n")

    report_md = ROOT_DIR / "arena_benchmark_latest.md"
    delta_json = ROOT_DIR / "arena_benchmark_delta.json"
    report_md.write_text("\n".join(md_lines), encoding="utf-8")
    delta_json.write_text(json.dumps({"summary": summary_line, "results": results}, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\n{summary_line}")
    print(f"Informe guardado en: {report_md}")
    print(f"Delta JSON guardado en: {delta_json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
