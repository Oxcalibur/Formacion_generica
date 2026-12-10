try:
    from google import genai
    from google.genai import types
except ImportError:
    genai = None
try:
    import pypdf
except ImportError:
    pypdf = None
try:
    from streamlit_gsheets import GSheetsConnection
except ImportError:
    GSheetsConnection = None
try:
    from herramientas_busqueda import buscar_youtube_externo, requiere_video_post_oct_2026, POST_OCT_2026_PREFIX
except ImportError:
    buscar_youtube_externo = None
    requiere_video_post_oct_2026 = None
    POST_OCT_2026_PREFIX = "2026-11-01"
try:
    from fpdf import FPDF
except ImportError:
    FPDF = None
import io
import math
import re
import unicodedata
import zipfile
import xml.etree.ElementTree as ET
import pandas as pd
import streamlit as st
import json
import os
import random
import time
try:
    import plotly.graph_objects as go
except ImportError:
    go = None
from typing import List, Dict, Any, Optional, Tuple
import datetime
from config import CLIENT_CONFIG
from specialists import (
    detect_case_switch,
    route_specialists,
    format_specialists_badge,
    get_priority_kb_folders,
    build_specialist_prompt_section,
    is_conceptual_question,
    score_domains,
)

# Definición de Cinturones (Gamificación)
BELTS = [
    {"name": "Cinturón Blanco", "color": "#ffffff", "threshold": 0},
    {"name": "Cinturón Amarillo", "color": "#ffff00", "threshold": 50},
    {"name": "Cinturón Naranja", "color": "#ffa500", "threshold": 150},
    {"name": "Cinturón Verde", "color": "#008000", "threshold": 300},
    {"name": "Cinturón Azul", "color": "#0000ff", "threshold": 500},
    {"name": "Cinturón Marrón", "color": "#a52a2a", "threshold": 800},
    {"name": "Cinturón Negro", "color": "#000000", "threshold": 1200},
]

def get_current_belt(score):
    """Determina el cinturón actual basado en la puntuación."""
    current = BELTS[0]
    for belt in BELTS:
        if score >= belt["threshold"]:
            current = belt
        else:
            break
    return current

def get_next_belt_data(score):
    """Calcula el progreso relativo hacia el siguiente nivel."""
    current_belt = get_current_belt(score)
    next_belt = None
    
    for belt in BELTS:
        if belt["threshold"] > current_belt["threshold"]:
            next_belt = belt
            break
            
    if next_belt:
        # Calcular porcentaje completado del nivel actual
        range_span = next_belt["threshold"] - current_belt["threshold"]
        progress = (score - current_belt["threshold"]) / range_span
        return {"next_name": next_belt["name"], "threshold": next_belt["threshold"], "progress": progress}
    
    return {"next_name": "Maestría Total", "threshold": score, "progress": 1.0}

def init_gemini():
    """Inicializa la API de Gemini. Requiere st.secrets o variable de entorno."""
    if genai is None:
        st.error("La librería 'google-genai' no está instalada. Por favor ejecuta: pip install -r requirements.txt vOVM")
        return None

    api_key = os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        try:
            api_key = st.secrets.get("GOOGLE_API_KEY")
        except Exception:
            api_key = None

    if not api_key:
        st.error("Falta la API Key de Google. Configúrala en .streamlit/secrets.toml o variables de entorno.")
        return None
    
    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(api_version="v1beta")
    )

MULTIMEDIA_FILENAMES = {"multimedia.csv", "video_index.json", "recursos.csv", "resources.csv"}
SUPPORTED_KB_EXTENSIONS = (".md", ".txt", ".csv", ".json", ".pdf")
SPANISH_STOPWORDS = {
    "de", "la", "el", "en", "y", "a", "que", "los", "las", "un", "una", "unos", "unas",
    "por", "con", "para", "del", "al", "es", "su", "sus", "se", "lo", "como", "mas",
    "pero", "si", "no", "o", "u", "mi", "mis", "me", "te", "le", "les", "nos", "hay",
    "son", "ser", "fue", "esta", "este", "esto", "estos", "estas", "ese", "esa", "eso",
    "sobre", "entre", "sin", "todo", "toda", "todos", "todas", "muy", "ya", "ha", "han",
    "puede", "puedo", "pueden", "quiero", "tengo", "tiene", "tienen", "hacer", "hola",
    "gracias", "buenas", "buenos", "dias", "tardes", "favor", "porque", "cuando", "donde",
    "cual", "cuales", "como", "quien", "quienes", "caso", "tema", "duda", "consulta",
}


def _normalize_search_text(text: str) -> str:
    """Normaliza texto en español (minúsculas y sin tildes) para búsquedas."""
    if not text:
        return ""
    nfd = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in nfd if unicodedata.category(c) != "Mn")


def _tokenize_search(text: str) -> List[str]:
    """Extrae tokens útiles (incluyendo números de artículos/años) descartando stopwords."""
    norm = _normalize_search_text(text)
    raw_tokens = re.findall(r"[a-z0-9]+", norm)
    return [t for t in raw_tokens if len(t) >= 2 and t not in SPANISH_STOPWORDS]


# Mapa de expansión semántica (lenguaje cotidiano del usuario -> terminología legal/fiscal exacta en knowledge_base)
LEGAL_QUERY_EXPANSIONS = [
    (
        ("echar", "no renovar", "no renovarle", "renovarle", "renovar", "finalizar", "terminar", "vence", "vencimiento", "prorroga", "necesidad", "hija", "hijo", "familiar", "5 anos", "7 anos"),
        "articulo 9 articulo 10 plazo minimo prorroga obligatoria necesidad familiares primer grado preaviso cuatro meses rdl 29/2026",
    ),
    (
        ("subir", "subida", "actualizar", "actualizacion", "ipc", "irav", "renta", "adenda", "novacion", "tope"),
        "articulo 17 articulo 18 articulo 19 articulo 6 determinacion renta actualizacion irav indice referencia obras mejora",
    ),
    (
        ("sin pagar", "no paga", "impago", "impagos", "debe", "deuda", "desahucio", "burofax", "enervar", "enervacion", "moroso"),
        "articulo 27 articulo 1569 articulo 22 articulo 439 articulo 440 articulo 441 desahucio falta pago resolucion enervacion conciliacion intermediacion vulnerabilidad",
    ),
    (
        ("fianza", "devolver", "devolucion", "danos", "desperfectos", "garantia adicional", "llaves"),
        "articulo 36 fianza garantia adicional devolucion mensualidad organismo autonomico",
    ),
    (
        ("marcha", "irse", "antes de tiempo", "desistir", "desistimiento", "penalizacion", "indemnizacion", "6 meses", "mes 6"),
        "articulo 11 desistimiento arrendatario seis meses indemnizacion",
    ),
    (
        ("habitacion", "habitaciones", "temporada", "temporal", "subarriendo", "cesion"),
        "articulo 2 articulo 3 articulo 8 articulo 17 vivienda temporal habitaciones cesion subarriendo rdl 29/2026",
    ),
    (
        ("obra", "obras", "reparacion", "reparaciones", "caldera", "averia", "goteras", "conservacion", "mejora"),
        "articulo 21 articulo 22 articulo 23 articulo 19 conservacion vivienda pequenas reparaciones obras mejora",
    ),
    (
        ("comunidad", "vecinos", "derrama", "junta", "propietarios", "turistico", "estatutos"),
        "propiedad horizontal junta propietarios derrama vivienda uso turistico",
    ),
    (
        ("irpf", "declarar", "renta", "hacienda", "deducir", "deducible", "amortizacion", "reduccion", "impuestos alquiler", "sociedades"),
        "articulo 21 articulo 22 articulo 23 articulo 13 articulo 14 lirpf rendimientos capital inmobiliario amortizacion 3 por ciento reduccion",
    ),
    (
        ("itp", "ajd", "comprar", "compra", "valor de referencia", "escritura", "impuestos compra", "gastos compra"),
        "articulo 7 articulo 10 itp ajd valor referencia catastro tabla itp gastos compra",
    ),
    (
        ("hipoteca", "prestamo", "fein", "cirbe", "dti", "ltv", "apalancamiento", "banco", "financiacion", "inversion", "rentabilidad", "roce"),
        "articulo 14 articulo 23 lcci fein gastos hipoteca cirbe dti ltv apalancamiento rentabilidad roce framework",
    ),
    (
        ("decreto", "decreto ley", "rdl", "29/2026", "28/2026", "ultimo decreto", "cambios normativos"),
        "real decreto-ley 29/2026 real decreto-ley 28/2026 prorroga extraordinaria indemnizacion actualizacion 2 por ciento irpf 100 temporal habitaciones desahucios vulnerabilidad tanteo retracto",
    ),
    (
        ("compraventa", "arras", "flip", "flipping", "escriturar", "vicios ocultos", "entrega de posesion", "saneamiento"),
        "articulo 1445 articulo 1454 arras compraventa saneamiento vicios ocultos entrega posesion fraude de ley resolucion mutuo acuerdo",
    ),
]


def _expand_query_with_legal_terms(query_text: str) -> str:
    """Expande lenguaje cotidiano del usuario hacia los artículos y términos exactos de la normativa."""
    norm = _normalize_search_text(query_text)
    extra = []
    for triggers, expansion in LEGAL_QUERY_EXPANSIONS:
        if any(t in norm for t in triggers):
            extra.append(expansion)
    return f"{query_text} {' '.join(extra)}" if extra else query_text


def _extract_article_refs(text: str) -> List[str]:
    """Detecta referencias explícitas a artículos o normas (ej. 'art 11', '29/2026', '1566')."""
    norm = _normalize_search_text(text)
    refs = []
    for match in re.finditer(r"(?:articulo|art\.?)\s*(\d+(?:\.\d+)?)", norm):
        refs.append(f"articulo {match.group(1)}")
    for match in re.finditer(r"\b(\d{1,2}/\d{4})\b", norm):
        refs.append(match.group(1))
    return refs


def _split_document_into_sections(rel_path: str, folder: str, content: str) -> List[Dict[str, Any]]:
    """Divide un documento Markdown/texto en secciones lógicas (por encabezados/artículos)."""
    doc_meta = ""
    body = content

    # Extraer frontmatter YAML si existe
    fm_match = re.match(r"^---\s*\n(.*?)\n---\s*\n", content, flags=re.DOTALL)
    if fm_match:
        doc_meta = fm_match.group(1).strip()
        body = content[fm_match.end():]

    # Dividir por encabezados Markdown (#, ##, ###)
    heading_pattern = re.compile(r"(?m)^(#{1,3}\s+.+)$")
    matches = list(heading_pattern.finditer(body))

    raw_sections = []
    if matches:
        preamble = body[:matches[0].start()].strip()
        if preamble:
            raw_sections.append(("Introducción", preamble))
        for idx, match in enumerate(matches):
            heading = match.group(1).strip()
            start = match.start()
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(body)
            sec_text = body[start:end].strip()
            if sec_text:
                raw_sections.append((heading, sec_text))
    else:
        raw_sections.append((os.path.basename(rel_path), body.strip()))

    # Trocear secciones demasiado largas manteniendo límites de párrafo
    final_sections = []
    max_chunk_chars = 3500
    sec_counter = 0
    for heading, sec_text in raw_sections:
        if len(sec_text) <= max_chunk_chars:
            final_sections.append({
                "rel_path": rel_path,
                "folder": folder,
                "heading": heading,
                "doc_meta": doc_meta,
                "text": sec_text,
                "index": sec_counter,
            })
            sec_counter += 1
        else:
            paragraphs = sec_text.split("\n\n")
            current_chunk = ""
            part_num = 1
            for para in paragraphs:
                if current_chunk and len(current_chunk) + len(para) + 2 > max_chunk_chars:
                    final_sections.append({
                        "rel_path": rel_path,
                        "folder": folder,
                        "heading": f"{heading} (parte {part_num})",
                        "doc_meta": doc_meta,
                        "text": current_chunk.strip(),
                        "index": sec_counter,
                    })
                    sec_counter += 1
                    part_num += 1
                    current_chunk = f"{heading}\n{para}"
                else:
                    current_chunk = f"{current_chunk}\n\n{para}" if current_chunk else para
            if current_chunk.strip():
                final_sections.append({
                    "rel_path": rel_path,
                    "folder": folder,
                    "heading": f"{heading} (parte {part_num})" if part_num > 1 else heading,
                    "doc_meta": doc_meta,
                    "text": current_chunk.strip(),
                    "index": sec_counter,
                })
                sec_counter += 1

    return final_sections


@st.cache_data(show_spinner=False)
def load_knowledge_base_structured(folder_path: str) -> Dict[str, Any]:
    """
    Recorre recursivamente todas las subcarpetas de knowledge_base en orden alfabético/prioritario
    (ej. 01_Normativa_Estatal_Vigente, 02_Jurisprudencia_y_Criterios, 03_Plantillas_Accionables,
    04_Datos_Volatiles_y_CCAA) y carga documentos + secciones indexadas.
    """
    result: Dict[str, Any] = {"folders": {}, "documents": [], "sections": [], "total_chars": 0}
    if not folder_path or not os.path.exists(folder_path):
        return result

    for root, dirs, files in os.walk(folder_path):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d != "__pycache__")
        files = sorted(f for f in files if not f.startswith("."))

        rel_dir = os.path.relpath(root, folder_path).replace("\\", "/")
        if rel_dir != "." and rel_dir not in result["folders"]:
            result["folders"][rel_dir] = []

        for filename in files:
            if filename.lower() in MULTIMEDIA_FILENAMES:
                continue
            if not filename.lower().endswith(SUPPORTED_KB_EXTENSIONS):
                continue

            file_path = os.path.join(root, filename)
            rel_path = os.path.relpath(file_path, folder_path).replace("\\", "/")
            folder_label = rel_dir if rel_dir != "." else "raiz"

            content = ""
            if filename.lower().endswith(".pdf"):
                if pypdf:
                    try:
                        reader = pypdf.PdfReader(file_path)
                        content = "\n".join((page.extract_text() or "") for page in reader.pages)
                    except Exception as e:
                        st.warning(f"No se pudo leer PDF {rel_path}: {e}")
                        continue
                else:
                    continue
            else:
                try:
                    with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                        content = f.read()
                except Exception as e:
                    st.warning(f"No se pudo leer {rel_path}: {e}")
                    continue

            content = content.strip()
            if not content:
                continue

            result["folders"].setdefault(folder_label, []).append(rel_path)
            doc_sections = _split_document_into_sections(rel_path, folder_label, content)
            result["documents"].append({
                "rel_path": rel_path,
                "folder": folder_label,
                "filename": filename,
                "content": content,
                "char_count": len(content),
            })
            result["sections"].extend(doc_sections)
            result["total_chars"] += len(content)

    return result


@st.cache_data(show_spinner=False)
def load_knowledge_base(folder_path):
    """Lee recursivamente todos los documentos de knowledge_base y sus subcarpetas."""
    kb_data = load_knowledge_base_structured(folder_path)
    if not kb_data["documents"]:
        return ""

    parts = []
    for doc in kb_data["documents"]:
        parts.append(f"\n\n=== [{doc['folder']}] Documento: {doc['rel_path']} ===\n{doc['content']}")
    return "".join(parts)


def _build_kb_inventory(kb_data: Dict[str, Any]) -> str:
    """Construye un inventario compacto de carpetas y documentos reales disponibles en knowledge_base."""
    lines = ["=== INVENTARIO REAL DE DOCUMENTOS EN knowledge_base ==="]
    for folder, files in sorted(kb_data["folders"].items()):
        if files:
            lines.append(f"- {folder}/ ({len(files)} documentos): " + ", ".join(os.path.basename(f) for f in files))
        else:
            lines.append(f"- {folder}/: (carpeta actualmente vacía — no inventes documentos ni criterios de esta carpeta)")
    return "\n".join(lines)


def retrieve_relevant_knowledge(
    folder_path: str,
    query: str,
    history: Optional[list] = None,
    max_chars: int = 130000,
    priority_folders: Optional[Tuple[str, ...]] = None,
) -> str:
    """
    Recupera contexto documental relevante recorriendo TODAS las carpetas de knowledge_base
    (01_Normativa_Estatal_Vigente a 06_Estrategia_Inversion_y_Mercado), usando expansión
    semántica legal para que el lenguaje cotidiano recupere siempre los artículos exactos.
    """
    kb_data = load_knowledge_base_structured(folder_path)
    if not kb_data["documents"]:
        return "No hay documentos cargados en knowledge_base."

    inventory = _build_kb_inventory(kb_data)

    # Si toda la base documental cabe holgadamente en el presupuesto, devolverla íntegra
    if kb_data["total_chars"] <= max_chars:
        full_docs = "\n\n".join(
            f"=== [{doc['folder']}] Documento: {doc['rel_path']} ===\n{doc['content']}"
            for doc in kb_data["documents"]
        )
        return f"{inventory}\n\n{full_docs}"

    # Combinar la consulta actual con los últimos mensajes del usuario y expandir términos legales
    user_texts = [query or ""]
    if history:
        recent_user_msgs = [m.get("content", "") for m in history[-8:] if m.get("role") == "user"]
        user_texts.extend(recent_user_msgs[-4:])
    raw_combined_query = " ".join(user_texts)
    combined_query = _expand_query_with_legal_terms(raw_combined_query)
    query_tokens = _tokenize_search(combined_query)
    query_token_set = set(query_tokens)
    article_refs = _extract_article_refs(combined_query)

    sections = kb_data["sections"]
    num_sections = max(1, len(sections))

    # Calcular frecuencia documental por token (IDF simple)
    doc_freq: Dict[str, int] = {}
    section_token_sets: List[set] = []
    section_heading_sets: List[set] = []
    section_norms: List[str] = []
    section_head_norms: List[str] = []

    for sec in sections:
        head_norm = _normalize_search_text(f"{sec['heading']}\n{sec['doc_meta']}")
        sec_norm = _normalize_search_text(f"{sec['heading']}\n{sec['doc_meta']}\n{sec['text']}")
        sec_tokens = set(_tokenize_search(sec_norm))
        head_tokens = set(_tokenize_search(f"{sec['folder']} {sec['rel_path']} {head_norm}"))
        section_head_norms.append(head_norm)
        section_norms.append(sec_norm)
        section_token_sets.append(sec_tokens)
        section_heading_sets.append(head_tokens)
        for tok in sec_tokens:
            doc_freq[tok] = doc_freq.get(tok, 0) + 1

    # Detectar intención de fiscalidad / financiación / inversión para priorizar 05_ y 06_
    norm_combined_query = _normalize_search_text(raw_combined_query)
    fiscal_fin_inv_terms = (
        "irpf", "itp", "ajd", "impuesto", "amortizacion", "deducir", "deducible",
        "reduccion", "base imponible", "valor de referencia", "hipoteca", "lcci",
        "fein", "cirbe", "dti", "ltv", "prestamo", "apalancamiento", "financiacion",
        "inversion", "rentabilidad", "roce", "cash flow", "ticket bajo", "patrimonial",
        "sociedad", "persona juridica", "comprar piso", "gastos de compra"
    )
    is_fiscal_fin_inv = any(term in norm_combined_query for term in fiscal_fin_inv_terms)

    # Documentos compactos clave (<= 9 KB: RDL 29/2026, guías de estrategia/IRPF/ITP/financiación, datos CCAA)
    always_include_paths = {doc["rel_path"] for doc in kb_data["documents"] if doc["char_count"] <= 9000}

    scored = []
    for idx, sec in enumerate(sections):
        score = 0.0
        sec_tokens = section_token_sets[idx]
        head_tokens = section_heading_sets[idx]
        sec_norm = section_norms[idx]
        head_norm = section_head_norms[idx]

        for tok in query_token_set:
            if tok in sec_tokens:
                idf = math.log((num_sections + 1) / (doc_freq.get(tok, 1) + 1)) + 1.0
                score += idf
                if tok in head_tokens:
                    score += idf * 1.8

        for ref in article_refs:
            # Coincidencia exacta de número de artículo en el encabezado (ej. "### artículo 10" vs "artículo 100")
            if re.search(rf"\b{re.escape(ref)}\b", head_norm):
                score += 25.0
            elif re.search(rf"\b{re.escape(ref)}\b", sec_norm):
                score += 6.0

        # Bonificación contextual según especialista activo y carpeta documental (01_ a 06_)
        if priority_folders and sec["folder"] in priority_folders:
            score += 3.5
        elif is_fiscal_fin_inv and (sec["folder"].startswith("05_") or sec["folder"].startswith("06_")):
            score += 2.5
        elif sec["folder"].startswith("01_"):
            score += 0.4
        elif sec["folder"].startswith("02_"):
            score += 0.3
        elif sec["folder"].startswith("03_"):
            score += 0.25
        elif sec["folder"].startswith("04_"):
            score += 0.2
        elif sec["folder"].startswith("05_"):
            score += 0.35
        elif sec["folder"].startswith("06_"):
            score += 0.35

        if sec["rel_path"] in always_include_paths:
            score += 100.0

        scored.append((score, idx, sec))

    scored.sort(key=lambda x: x[0], reverse=True)

    selected_indices = set()
    used_chars = len(inventory) + 200

    # Garantizar al menos 2 secciones representativas de cada carpeta no vacía
    populated_folders = [f for f, files in sorted(kb_data["folders"].items()) if files]
    for folder_name in populated_folders:
        added_for_folder = 0
        for score, idx, sec in scored:
            if sec["folder"] == folder_name and idx not in selected_indices:
                sec_len = len(sec["text"]) + 120
                if used_chars + sec_len <= max_chars:
                    selected_indices.add(idx)
                    used_chars += sec_len
                    added_for_folder += 1
                if added_for_folder >= 2:
                    break

    # Rellenar el resto del presupuesto con las secciones más relevantes globalmente
    for score, idx, sec in scored:
        if idx in selected_indices:
            continue
        sec_len = len(sec["text"]) + 120
        if used_chars + sec_len > max_chars:
            continue
        selected_indices.add(idx)
        used_chars += sec_len

    # Ordenar secciones seleccionadas por carpeta, documento y posición natural
    selected_sections = [sections[i] for i in sorted(selected_indices)]
    blocks = [inventory, "\n=== FRAGMENTOS RECUPERADOS DE LA BASE DOCUMENTAL (POR PRIORIDAD Y RELEVANCIA) ==="]
    for sec in selected_sections:
        blocks.append(f"\n--- [{sec['folder']}] {sec['rel_path']} | {sec['heading']} ---\n{sec['text']}")

    return "\n".join(blocks)


def _sample_knowledge_for_training(folder_path: Optional[str], knowledge_context: str = "", max_chars: int = 24000) -> str:
    """Obtiene una muestra equilibrada de todos los documentos de knowledge_base para exámenes y temas del Dojo."""
    if folder_path and os.path.exists(folder_path):
        kb_data = load_knowledge_base_structured(folder_path)
        docs = kb_data["documents"]
        if docs:
            per_doc = max(2000, max_chars // len(docs))
            parts = []
            for doc in docs:
                parts.append(f"=== [{doc['folder']}] {doc['rel_path']} ===\n{doc['content'][:per_doc]}")
            return "\n\n".join(parts)[:max_chars]
    return knowledge_context[:max_chars] if knowledge_context else ""

@st.cache_data(show_spinner=False)
def load_multimedia_resources(folder_path):
    """Carga el índice de recursos multimedia desde un CSV en la base de conocimiento."""
    if not os.path.exists(folder_path):
        return []
        
    # Prioridad: Índice enriquecido (JSON) generado por generador_indice.py
    json_index_path = os.path.join(folder_path, "video_index.json")
    if os.path.exists(json_index_path):
        try:
            with open(json_index_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
                return list(data.values()) # Convertir a lista para el prompt
        except Exception as e:
            print(f"Error leyendo video_index.json: {e}")

    possible_files = ["multimedia.csv", "recursos.csv", "resources.csv"]
    
    for filename in possible_files:
        file_path = os.path.join(folder_path, filename)
        if os.path.exists(file_path):
            try:
                # Se espera un CSV con cabeceras: Title, URL, Type, Description (opcional)
                df = pd.read_csv(file_path)
                # Rellenar nulos para evitar errores en JSON
                df = df.fillna("")
                return df.to_dict(orient="records")
            except Exception as e:
                print(f"Error leyendo {filename}: {e}")
    return []

def generate_quiz_questions(topic, difficulty, role, knowledge_context=""):
    """Genera 5 preguntas usando Gemini en formato JSON."""
    client = init_gemini()
    if not client:
        # Retorno Mock si no hay API Key para que la app no rompa al probar
        return [
            {"question": "Pregunta de prueba 1 (Configura API Key)", "options": ["A", "B", "C"], "answer": "A"},
            {"question": "Pregunta de prueba 2", "options": ["A", "B", "C"], "answer": "B"},
            {"question": "Pregunta de prueba 3", "options": ["A", "B", "C"], "answer": "C"},
            {"question": "Pregunta de prueba 4", "options": ["A", "B", "C"], "answer": "A"},
            {"question": "Pregunta de prueba 5", "options": ["A", "B", "C"], "answer": "B"},
        ]

    model_name = CLIENT_CONFIG.get("ai_model_fast", "gemini-2.5-flash")

    kb_folder = CLIENT_CONFIG.get("knowledge_base_folder")
    if topic and kb_folder and os.path.exists(kb_folder):
        sampled_context = retrieve_relevant_knowledge(kb_folder, topic, max_chars=24000)
    else:
        sampled_context = _sample_knowledge_for_training(kb_folder, knowledge_context, max_chars=24000)

    prompt = f"""
    Actúa como un generador de exámenes experto en derecho de arrendamientos urbanos en España para propietarios particulares.
    Tu objetivo es crear un test de evaluación de 5 preguntas prácticas y exactas basado en la documentación legal proporcionada.
    
    BASE DE CONOCIMIENTO (CONTENIDO FUENTE):
    {sampled_context if sampled_context.strip() else "No hay documentos cargados. Usa conocimiento general de la LAU en España."}
    
    CONFIGURACIÓN DEL EXAMEN:
    - Tema sugerido: '{topic}'
    - Dificultad: {difficulty}
    - Perfil del usuario: {role}
    
    REGLAS DE GENERACIÓN:
    1. ENFOQUE PRÁCTICO PARA PROPIETARIOS: Diseña preguntas claras, sin jerga innecesaria, sobre situaciones reales de alquiler en España (contratos, fianzas, subidas de renta, prórrogas, desistimiento, desahucios, comunidad de propietarios, RDL 29/2026).
    2. PRIORIDAD DE CONTENIDO: Basa las preguntas EXCLUSIVAMENTE en la Base de Conocimiento proporcionada. Nunca inventes artículos, porcentajes ni plazos que no figuren en los documentos.
    3. DINAMISMO: Varía entre casos prácticos breves, plazos legales y verificación de derechos/obligaciones del propietario.
    4. FORMATO DE SALIDA: Responde ÚNICAMENTE con un JSON válido (lista de objetos).
    
    Ejemplo de estructura JSON requerida:
    [
        {{"question": "¿Qué plazo mínimo de preaviso...?", "options": ["A", "B", "C"], "answer": "A"}}
    ]
    """
    
    try:
        response = llamar_gemini_con_rotacion_y_reintento(
            model_name=model_name,
            contents=prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json")
        )
        text_response = response.text
        return json.loads(text_response)
    except (json.JSONDecodeError, Exception) as e:
        st.error(f"Error generando preguntas: {e}")
        return []

def evaluate_quiz(questions, user_answers):
    """Evalúa las respuestas y devuelve la puntuación."""
    score = 0
    results = []
    
    for i, q in enumerate(questions):
        correct_answer_key = q.get("answer")
        options = q.get("options", [])
        user_ans = user_answers.get(i)

        # Lógica de comparación robusta
        # Si la respuesta es una letra (A, B, C...), la convierte al texto de la opción
        correct_answer_text = correct_answer_key
        if isinstance(correct_answer_key, str) and len(correct_answer_key) == 1 and 'A' <= correct_answer_key.upper() <= 'Z':
            try:
                # Convertir 'A' -> 0, 'B' -> 1, etc.
                option_index = ord(correct_answer_key.upper()) - ord('A')
                if 0 <= option_index < len(options):
                    correct_answer_text = options[option_index]
            except (TypeError, IndexError):
                pass # Mantener la clave original si algo falla
        is_correct = (user_ans == correct_answer_text)
        
        if is_correct:
            score += 10 # 10 puntos por respuesta correcta
            
        results.append({
            "question": q["question"],
            "user_answer": user_ans,
            "correct_answer": correct_answer_text,
            "is_correct": is_correct
        })
        
    return score, results

def llamar_gemini_con_rotacion_y_reintento(model_name, contents, config=None, max_retries=3):
    """Intenta enviar la petición rotando entre múltiples API Keys si recibe un Error 429."""
    api_keys = []
    try:
        for key in st.secrets:
            if key.startswith("GOOGLE_API_KEY"):
                val = str(st.secrets[key] or "").strip().strip('"').strip("'")
                if val and val not in api_keys:
                    api_keys.append(val)
    except Exception:
        pass
        
    if not api_keys:
        single_key = str(os.environ.get("GOOGLE_API_KEY") or "").strip().strip('"').strip("'")
        if single_key:
            api_keys.append(single_key)
            
    if not api_keys:
        raise ValueError("No se encontraron API Keys configuradas.")

    last_error = None
    for attempt in range(max_retries):
        random.shuffle(api_keys)
        for key in api_keys:
            try:
                print(f"🔄 GEMINI API: Intentando con API Key terminada en ...{key[-4:]}")
                client_temp = genai.Client(
                    api_key=key,
                    http_options=types.HttpOptions(api_version="v1beta")
                )
                return client_temp.models.generate_content(
                    model=model_name,
                    contents=contents,
                    config=config
                )
            except Exception as e:
                error_str = str(e).upper()
                transient_errors = (
                    "429", "RESOURCE_EXHAUSTED", "QUOTA",
                    "503", "500", "504", "UNAVAILABLE", "TIMED OUT", "TIMEOUT",
                    "DEADLINE_EXCEEDED", "OVERLOADED", "INTERNAL",
                )
                if any(tok in error_str for tok in transient_errors):
                    print(f"⚠️ Error transitorio ({error_str[:60]}) con key ...{key[-4:]}. Reintentando...")
                    last_error = e
                    continue
                else:
                    raise e
        
        if attempt < max_retries - 1:
            sleep_time = 3 * (attempt + 1)
            print(f"⏳ Todas las llaves agotadas. Esperando {sleep_time}s antes de reintentar...")
            time.sleep(sleep_time)
            
    raise last_error or Exception("Cuota agotada en TODAS las API Keys.")


LEGAL_DISCLAIMER_PDF = (
    "Orientación jurídica, fiscal y financiera automatizada basada en la normativa española vigente. "
    "No sustituye el asesoramiento personalizado de un abogado colegiado, asesor fiscal o entidad financiera."
)


def _sanitize_pdf_text(text: str, allow_euro_cp1252: bool = False) -> str:
    """Limpia sintaxis Markdown básica, comillas tipográficas y emojis para evitar errores de codificación PDF."""
    if not text:
        return ""
    replacements = {
        "“": '"',
        "”": '"',
        "‘": "'",
        "’": "'",
        "–": "-",
        "—": "-",
        "…": "...",
        "•": "-",
        "▪": "-",
        "\u00a0": " ",
        "\t": "    ",
    }
    if not allow_euro_cp1252:
        replacements["€"] = "EUR"
    for src, dst in replacements.items():
        text = text.replace(src, dst)

    # Quitar formato inline de Markdown (**negrita**, *cursiva*, `código`)
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"__(.+?)__", r"\1", text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    # Quitar enlaces Markdown [texto](url) dejando el texto visible
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1 (\2)", text)

    encoding = "cp1252" if allow_euro_cp1252 else "latin-1"
    cleaned_chars = []
    for ch in text:
        try:
            ch.encode(encoding)
            cleaned_chars.append(ch)
        except UnicodeEncodeError:
            # Descartar emojis u otros caracteres fuera del juego de la fuente
            continue
    return "".join(cleaned_chars)


def _slugify_filename(title: str, default: str = "documento_legal") -> str:
    """Genera un nombre de archivo PDF limpio y seguro."""
    norm = _normalize_search_text(title or default)
    slug = re.sub(r"[^a-z0-9]+", "_", norm).strip("_")
    return f"{slug[:60] or default}.pdf"


def _generate_simple_pdf_bytes(title: str, markdown_text: str, include_disclaimer: bool = True) -> bytes:
    """
    Generador PDF 1.4 puro en Python (sin dependencias externas) con WinAnsiEncoding.
    Sirve como respaldo automático si fpdf2 no está instalado en el entorno.
    """
    import textwrap

    def _pdf_escape(s: str) -> str:
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    safe_title = _sanitize_pdf_text(title or "Documento Legal", allow_euro_cp1252=True)
    fecha_str = datetime.datetime.now().strftime("%d/%m/%Y")

    # Preparar líneas con estilo: (texto, font_name, font_size, line_height)
    styled_lines: List[tuple] = [
        (safe_title, "F2", 14, 20),
        (f"Asesor Legal Inmobiliario  |  Fecha: {fecha_str}", "F1", 9, 14),
        ("-" * 88, "F1", 9, 14),
    ]

    for raw_line in (markdown_text or "").splitlines():
        stripped = raw_line.strip()
        if not stripped:
            styled_lines.append(("", "F1", 10, 8))
            continue
        if stripped in ("---", "***", "___"):
            styled_lines.append(("-" * 88, "F1", 9, 12))
            continue

        if stripped.startswith("### "):
            txt = _sanitize_pdf_text(stripped[4:], allow_euro_cp1252=True)
            for w in textwrap.wrap(txt, width=78) or [""]:
                styled_lines.append((w, "F2", 11, 15))
        elif stripped.startswith("## "):
            txt = _sanitize_pdf_text(stripped[3:], allow_euro_cp1252=True)
            styled_lines.append(("", "F1", 10, 4))
            for w in textwrap.wrap(txt, width=74) or [""]:
                styled_lines.append((w, "F2", 12, 16))
        elif stripped.startswith("# "):
            txt = _sanitize_pdf_text(stripped[2:], allow_euro_cp1252=True)
            styled_lines.append(("", "F1", 10, 6))
            for w in textwrap.wrap(txt, width=68) or [""]:
                styled_lines.append((w, "F2", 13, 18))
        else:
            is_bullet = stripped.startswith(("- ", "* "))
            prefix = "  - " if is_bullet else ""
            body = stripped[2:] if is_bullet else stripped
            txt = _sanitize_pdf_text(body, allow_euro_cp1252=True)
            wrapped = textwrap.wrap(txt, width=82 if is_bullet else 86) or [""]
            for i, w in enumerate(wrapped):
                styled_lines.append(((prefix if i == 0 else ("    " if is_bullet else "")) + w, "F1", 10, 14))

    if include_disclaimer:
        styled_lines.append(("", "F1", 10, 10))
        styled_lines.append(("-" * 88, "F1", 8, 12))
        for w in textwrap.wrap(LEGAL_DISCLAIMER_PDF, width=95):
            styled_lines.append((w, "F1", 8, 11))

    # Paginación A4 (595 x 842 pt)
    page_w, page_h = 595, 842
    margin_x, top_y, bottom_y = 50, 790, 55
    pages_lines: List[List[tuple]] = []
    cur_page: List[tuple] = []
    y = top_y

    for line_item in styled_lines:
        lh = line_item[3]
        if y - lh < bottom_y and cur_page:
            pages_lines.append(cur_page)
            cur_page = []
            y = top_y
        cur_page.append((line_item[0], line_item[1], line_item[2], y))
        y -= lh
    if cur_page:
        pages_lines.append(cur_page)

    # Ensamblar objetos PDF 1.4
    objects: List[bytes] = []

    def add_obj(content: bytes) -> int:
        objects.append(content)
        return len(objects)

    font1_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    font2_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")

    page_ids = []
    total_pages = len(pages_lines)
    pages_placeholder_id = add_obj(b"")  # Se rellena al final

    for page_idx, plines in enumerate(pages_lines, start=1):
        cmds = ["BT"]
        for txt, fname, fsize, ypos in plines:
            if txt:
                safe_cmd_txt = _pdf_escape(txt)
                cmds.append(f"/{fname} {fsize} Tf 1 0 0 1 {margin_x} {ypos} Tm ({safe_cmd_txt}) Tj")
        footer_txt = _pdf_escape(f"Pagina {page_idx} de {total_pages}")
        cmds.append(f"/F1 8 Tf 1 0 0 1 {page_w - 110} 30 Tm ({footer_txt}) Tj")
        cmds.append("ET")
        stream_bytes = "\n".join(cmds).encode("cp1252", errors="replace")
        stream_obj = (
            f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream"
        )
        content_id = add_obj(stream_obj)
        page_obj = (
            f"<< /Type /Page /Parent {pages_placeholder_id} 0 R "
            f"/MediaBox [0 0 {page_w} {page_h}] "
            f"/Resources << /Font << /F1 {font1_id} 0 R /F2 {font2_id} 0 R >> >> "
            f"/Contents {content_id} 0 R >>"
        ).encode("ascii")
        page_ids.append(add_obj(page_obj))

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[pages_placeholder_id - 1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii")
    catalog_id = add_obj(f"<< /Type /Catalog /Pages {pages_placeholder_id} 0 R >>".encode("ascii"))

    out = io.BytesIO()
    out.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for i, obj in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(f"{i} 0 obj\n".encode("ascii"))
        out.write(obj)
        out.write(b"\nendobj\n")

    xref_pos = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    out.write(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.write(f"{off:010d} 00000 n \n".encode("ascii"))
    out.write(
        f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return out.getvalue()


def generate_pdf_bytes(title: str, markdown_text: str, include_disclaimer: bool = True) -> bytes:
    """
    Genera un documento PDF en memoria (bytes) listo para descargar en Streamlit.
    Usa fpdf2 cuando está disponible y un generador PDF 1.4 puro como respaldo automático.
    """
    if FPDF is None:
        return _generate_simple_pdf_bytes(title, markdown_text, include_disclaimer=include_disclaimer)

    safe_title = _sanitize_pdf_text(title or "Documento Legal", allow_euro_cp1252=False)
    fecha_str = datetime.datetime.now().strftime("%d/%m/%Y")

    class LegalPDF(FPDF):
        def header(self):
            self.set_x(self.l_margin)
            self.set_font("Helvetica", "B", 12)
            self.set_text_color(30, 58, 95)
            self.multi_cell(self.epw, 6.5, safe_title[:110], align="L")
            self.set_x(self.l_margin)
            self.set_font("Helvetica", "", 8)
            self.set_text_color(110, 110, 110)
            self.multi_cell(self.epw, 4.5, f"Asesor Legal Inmobiliario  |  Fecha: {fecha_str}", align="L")
            self.set_draw_color(200, 210, 220)
            y_line = self.get_y() + 1.5
            self.line(self.l_margin, y_line, self.w - self.r_margin, y_line)
            self.set_y(y_line + 4.5)
            self.set_x(self.l_margin)

        def footer(self):
            self.set_y(-18)
            self.set_draw_color(220, 220, 220)
            self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
            self.set_y(-16)
            self.set_x(self.l_margin)
            self.set_font("Helvetica", "I", 7)
            self.set_text_color(120, 120, 120)
            if include_disclaimer:
                self.multi_cell(self.epw - 22, 3.5, _sanitize_pdf_text(LEGAL_DISCLAIMER_PDF), align="L")
            self.set_y(-11)
            self.set_x(self.l_margin)
            self.set_font("Helvetica", "", 8)
            self.cell(self.epw, 5, f"Página {self.page_no()}/{{nb}}", 0, 0, "R")

    def _write_block(pdf_obj, text_val: str, line_h: float = 5.5, indent: float = 0.0, align: str = "L"):
        """Escribe un bloque de texto forzando siempre el cursor al margen izquierdo (evita desbordamiento en fpdf2)."""
        pdf_obj.set_x(pdf_obj.l_margin + indent)
        pdf_obj.multi_cell(pdf_obj.epw - indent, line_h, text_val, align=align)
        pdf_obj.set_x(pdf_obj.l_margin)

    try:
        pdf = LegalPDF(orientation="P", unit="mm", format="A4")
        pdf.alias_nb_pages()
        pdf.set_auto_page_break(auto=True, margin=22)
        pdf.set_margins(18, 16, 18)
        pdf.add_page()

        for raw_line in (markdown_text or "").splitlines():
            stripped = raw_line.strip()
            pdf.set_x(pdf.l_margin)

            if not stripped:
                pdf.ln(3)
                continue

            if stripped in ("---", "***", "___"):
                pdf.ln(2)
                pdf.set_draw_color(210, 210, 210)
                y_hr = pdf.get_y()
                pdf.line(pdf.l_margin, y_hr, pdf.w - pdf.r_margin, y_hr)
                pdf.set_y(y_hr + 3)
                pdf.set_x(pdf.l_margin)
                continue

            # Detectar línea completa en negrita (**TÍTULO** o **PRIMERA. OBJETO.**)
            is_full_bold = (
                stripped.startswith("**")
                and stripped.endswith("**")
                and stripped.count("**") == 2
                and len(stripped) > 4
            )

            if stripped.startswith("# "):
                pdf.ln(2)
                pdf.set_font("Helvetica", "B", 13)
                pdf.set_text_color(25, 45, 75)
                _write_block(pdf, _sanitize_pdf_text(stripped[2:]), line_h=7)
                pdf.ln(1.5)
            elif stripped.startswith("## "):
                pdf.ln(2.5)
                pdf.set_font("Helvetica", "B", 11)
                pdf.set_text_color(30, 58, 95)
                _write_block(pdf, _sanitize_pdf_text(stripped[3:]), line_h=6.5)
                pdf.ln(1)
            elif stripped.startswith("### "):
                pdf.ln(2)
                pdf.set_font("Helvetica", "B", 10.5)
                pdf.set_text_color(40, 65, 100)
                _write_block(pdf, _sanitize_pdf_text(stripped[4:]), line_h=6)
                pdf.ln(0.5)
            elif is_full_bold:
                pdf.ln(2)
                pdf.set_font("Helvetica", "B", 10.5)
                pdf.set_text_color(30, 50, 80)
                _write_block(pdf, _sanitize_pdf_text(stripped[2:-2]), line_h=6)
                pdf.ln(0.5)
            elif stripped.startswith(("- ", "* ")):
                pdf.set_font("Helvetica", "", 10)
                pdf.set_text_color(40, 40, 40)
                _write_block(pdf, "- " + _sanitize_pdf_text(stripped[2:]), line_h=5.5, indent=4.0)
                pdf.ln(0.8)
            else:
                pdf.set_font("Helvetica", "", 10)
                pdf.set_text_color(40, 40, 40)
                _write_block(pdf, _sanitize_pdf_text(stripped), line_h=5.5)
                pdf.ln(1.2)

        output = pdf.output()
        return bytes(output) if isinstance(output, (bytes, bytearray)) else output.encode("latin-1")
    except Exception:
        return _generate_simple_pdf_bytes(title, markdown_text, include_disclaimer=include_disclaimer)


def _extract_generated_documents(text: str) -> tuple:
    """
    Extrae bloques [DOCUMENT title="..."]...[/DOCUMENT] de la respuesta del modelo,
    limpiando posibles comillas invertidas (`) o bloques markdown (```) que el modelo añada alrededor.
    Devuelve (texto_limpio_para_chat, lista_de_documentos).
    """
    documents = []
    pattern = re.compile(
        r'(?:`{1,3}(?:markdown|md|text)?\s*\n?)?\[DOCUMENT(?:\s+title\s*=\s*"([^"]+)")?\s*\](.*?)\[/DOCUMENT\](?:\s*\n?`{1,3})?',
        flags=re.DOTALL | re.IGNORECASE,
    )

    def _replace_match(match):
        raw_title = (match.group(1) or "Documento_Legal").strip()
        doc_body = (match.group(2) or "").strip()
        # Limpiar posibles backticks residuales al inicio/fin del contenido del documento
        doc_body = re.sub(r'^`{1,3}(?:markdown|md|text)?\s*\n?', '', doc_body)
        doc_body = re.sub(r'\n?`{1,3}\s*$', '', doc_body).strip()
        if not doc_body:
            return ""
        clean_title = raw_title.replace("_", " ").strip()
        documents.append({
            "title": clean_title,
            "filename": _slugify_filename(raw_title),
            "content": doc_body,
        })
        return f"\n\n---\n### 📄 {clean_title}\n\n{doc_body}\n---\n"

    cleaned_text = pattern.sub(_replace_match, text).strip()
    return cleaned_text, documents


MAX_EPHEMERAL_FILE_BYTES = 15 * 1024 * 1024  # 15 MB máximo en memoria


PDF_WATERMARK_LINE_RE = re.compile(
    r"(?:click\s+to\s+buy|buy\s+now|pdf[-\s]?xchange|tracker[-\s]?software|camscanner|"
    r"scanned\s+(?:with|by)|escaneado\s+con|adobe\s+scan|foxit|nitro\s+pdf|wps\s+office|"
    r"ilovepdf|smallpdf|evaluation\s+(?:only|version|copy)|trial\s+version|demo\s+version|"
    r"unregistered|watermark|https?://\S+|www\.\S+|^(?:pag(?:ina)?\.?|page)?\s*\d+(?:\s*(?:/|de|of)\s*\d+)?\s*$)",
    re.IGNORECASE,
)


def _is_pdf_text_extraction_usable(page_texts: List[str]) -> Tuple[bool, str, str]:
    """
    Evalúa página por página si la extracción de texto de pypdf contiene contenido real
    o si se trata de un PDF escaneado con marcas de agua (ej. 'Click to BUY NOW! PDF-XChange Editor'),
    números de página repetidos o un PDF híbrido (portada digital + páginas escaneadas).
    Devuelve (es_texto_usable, texto_limpio, motivo).
    """
    if not page_texts:
        return False, "", "sin_paginas"

    num_pages = len(page_texts)

    # 1. Detectar líneas idénticas repetidas en >=50% de páginas (marcas de agua, cabeceras/pies repetitivos)
    repeated_lines = set()
    if num_pages >= 2:
        line_page_counts: Dict[str, int] = {}
        for ptext in page_texts:
            seen_in_page = {
                re.sub(r"\s+", " ", ln).strip().lower()
                for ln in (ptext or "").splitlines()
                if ln.strip()
            }
            for norm_ln in seen_in_page:
                line_page_counts[norm_ln] = line_page_counts.get(norm_ln, 0) + 1
        threshold = max(2, math.ceil(num_pages * 0.5))
        repeated_lines = {ln for ln, cnt in line_page_counts.items() if cnt >= threshold}

    # 2. Limpiar ruido de marcas de agua y líneas repetitivas por página
    cleaned_pages: List[str] = []
    usable_pages = 0
    total_meaningful_chars = 0

    for ptext in page_texts:
        kept_lines = []
        for raw_ln in (ptext or "").splitlines():
            ln = re.sub(r"\s+", " ", raw_ln).strip()
            if not ln:
                continue
            if ln.lower() in repeated_lines:
                continue
            if PDF_WATERMARK_LINE_RE.search(ln):
                continue
            kept_lines.append(ln)
        page_clean = "\n".join(kept_lines).strip()
        cleaned_pages.append(page_clean)
        meaningful_chars = len(re.findall(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9]", page_clean))
        total_meaningful_chars += meaningful_chars
        if meaningful_chars >= 100:
            usable_pages += 1

    avg_chars_per_page = total_meaningful_chars / max(1, num_pages)
    usable_ratio = usable_pages / max(1, num_pages)
    combined_clean = "\n\n".join(p for p in cleaned_pages if p).strip()

    if total_meaningful_chars < 200:
        return False, combined_clean, "texto_real_insuficiente_o_solo_marca_de_agua"
    if avg_chars_per_page < 180:
        return False, combined_clean, "densidad_texto_baja_pdf_escaneado"
    if num_pages >= 2 and usable_ratio < 0.70:
        return False, combined_clean, "pdf_hibrido_con_paginas_escaneadas"

    return True, combined_clean, "texto_nativo_completo"


def extract_ephemeral_document(uploaded_file) -> Dict[str, Any]:
    """
    Lee un documento subido por el usuario ÚNICAMENTE en memoria (sin guardarlo en disco ni en caché)
    para usarlo solo durante la conversación actual.
    Soporta PDF (texto nativo, escaneado, con marcas de agua o híbrido), DOCX, TXT, MD e imágenes (PNG/JPG/WEBP).
    """
    if uploaded_file is None:
        return {}

    filename = getattr(uploaded_file, "name", "documento")
    ext = os.path.splitext(filename)[1].lower()
    raw_bytes = uploaded_file.getvalue()

    if not raw_bytes:
        return {"error": "El archivo está vacío."}
    if len(raw_bytes) > MAX_EPHEMERAL_FILE_BYTES:
        return {"error": "El archivo supera el límite de 15 MB para lectura en memoria."}

    # 1. Imágenes (fotos de contrato, anexos o burofax)
    if ext in (".png", ".jpg", ".jpeg", ".webp"):
        mime_map = {
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".webp": "image/webp",
        }
        return {
            "name": filename,
            "mode": "binary",
            "mime_type": mime_map[ext],
            "raw_bytes": raw_bytes,
            "text": "",
            "summary": f"Imagen adjunta en memoria ({len(raw_bytes) // 1024} KB)",
        }

    # 2. PDF (validación inteligente por página: si es escaneado, tiene solo marcas de agua o es híbrido -> lectura visual directa)
    if ext == ".pdf":
        page_texts: List[str] = []
        raw_extracted_text = ""
        if pypdf:
            try:
                reader = pypdf.PdfReader(io.BytesIO(raw_bytes))
                page_texts = [(page.extract_text() or "").strip() for page in reader.pages]
                raw_extracted_text = "\n\n".join(t for t in page_texts if t).strip()
            except Exception:
                page_texts = []
                raw_extracted_text = ""

        is_usable, _, reason = _is_pdf_text_extraction_usable(page_texts)
        if is_usable and raw_extracted_text:
            return {
                "name": filename,
                "mode": "text",
                "mime_type": "application/pdf",
                "raw_bytes": None,
                "text": raw_extracted_text,
                "summary": f"PDF leído en memoria ({len(page_texts)} págs., {len(raw_extracted_text):,} caracteres)",
            }
        num_pages_info = f"{len(page_texts)} págs., " if page_texts else ""
        return {
            "name": filename,
            "mode": "binary",
            "mime_type": "application/pdf",
            "raw_bytes": raw_bytes,
            "text": "",
            "summary": f"PDF escaneado/visual listo para lectura directa en memoria ({num_pages_info}{max(1, len(raw_bytes) // 1024)} KB)",
        }

    # 3. Word (.docx) usando solo librería estándar (zipfile + ElementTree)
    if ext == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
                xml_content = zf.read("word/document.xml")
            root = ET.fromstring(xml_content)
            paragraphs = []
            for p in root.iter():
                if p.tag.endswith("}p"):
                    texts = [node.text for node in p.iter() if node.tag.endswith("}t") and node.text]
                    if texts:
                        paragraphs.append("".join(texts))
            extracted_text = "\n".join(paragraphs).strip()
            if not extracted_text:
                return {"error": "No se pudo extraer texto del documento Word (.docx)."}
            return {
                "name": filename,
                "mode": "text",
                "mime_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                "raw_bytes": None,
                "text": extracted_text,
                "summary": f"Word leído en memoria ({len(extracted_text):,} caracteres)",
            }
        except Exception as e:
            return {"error": f"No se pudo leer el archivo Word (.docx): {e}"}

    # 4. Texto plano (.txt, .md)
    if ext in (".txt", ".md"):
        try:
            extracted_text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            extracted_text = raw_bytes.decode("latin-1", errors="replace")
        extracted_text = extracted_text.strip()
        if not extracted_text:
            return {"error": "El archivo de texto está vacío."}
        return {
            "name": filename,
            "mode": "text",
            "mime_type": "text/plain",
            "raw_bytes": None,
            "text": extracted_text,
            "summary": f"Texto leído en memoria ({len(extracted_text):,} caracteres)",
        }

    return {"error": f"Formato no soportado ({ext}). Usa PDF, DOCX, TXT, MD o imagen (PNG/JPG)."}


# Capa 1: Perfil persistente del usuario (se mantiene entre casos distintos de la misma sesión)
USER_PROFILE_KEYS = {
    "arquetipo_detectado",
    "titularidad",
    "no_residente",
    "residencia_fiscal_ccaa",
    "viviendas_total_espana",
    "viviendas_en_zona_tensionada",
    "superficie_residencial_m2",
    "supera_1500_m2",
    "tiene_copropiedad",
    "objetivo_inversor",
    "gran_tenedor",
    "hechos_perfil",
}

# Capa 2: Estado del caso actual (exclusivo de un inmueble/operación; se reinicia al cambiar de caso)
CASE_ONLY_KEYS = {
    "ubicacion_inmueble_ccaa",
    "municipio_inmueble",
    "zona_tensionada",
    "modalidad_alquiler",
    "fecha_inicio_contrato",
    "hechos_caso",
    "especialistas_activos",
    "case_start_idx",
}

DEFAULT_SESSION_PROFILE: Dict[str, Any] = {
    # Perfil persistente del usuario
    "arquetipo_detectado": None,
    "titularidad": None,
    "no_residente": None,
    "residencia_fiscal_ccaa": None,
    "viviendas_total_espana": None,
    "viviendas_en_zona_tensionada": None,
    "superficie_residencial_m2": None,
    "supera_1500_m2": None,
    "tiene_copropiedad": None,
    "objetivo_inversor": None,
    "gran_tenedor": None,
    "hechos_perfil": [],
    # Estado efímero del caso actual
    "ubicacion_inmueble_ccaa": None,
    "municipio_inmueble": None,
    "zona_tensionada": None,
    "modalidad_alquiler": None,
    "fecha_inicio_contrato": None,
    "hechos_caso": [],
    "especialistas_activos": [],
    "case_start_idx": 0,
}

ALLOWED_PROFILE_KEYS = set(DEFAULT_SESSION_PROFILE.keys())
# Campos calculados exclusivamente por el motor determinista (el LLM no puede forzarlos sin datos atómicos)
ENGINE_DERIVED_KEYS = {"gran_tenedor", "arquetipo_detectado"}
CCAA_UMBRAL_5_ZONA_TENSIONADA = {"cataluna", "pais vasco", "navarra"}


def get_default_session_profile() -> Dict[str, Any]:
    """Devuelve una copia limpia de la memoria de sesión en 2 capas (perfil + caso actual)."""
    return {
        k: (list(v) if isinstance(v, list) else v)
        for k, v in DEFAULT_SESSION_PROFILE.items()
    }


def reset_case_state(profile: Optional[Dict[str, Any]], case_start_idx: int = 0) -> Dict[str, Any]:
    """
    Limpia exclusivamente los datos del caso/inmueble anterior (Capa 2) conservando
    el perfil persistente del usuario (Capa 1: titularidad, residencia, cartera total).
    """
    clean = get_default_session_profile()
    if isinstance(profile, dict):
        for k in USER_PROFILE_KEYS:
            if k in profile and profile[k] is not None:
                clean[k] = list(profile[k]) if isinstance(profile[k], list) else profile[k]
    clean["case_start_idx"] = max(0, int(case_start_idx or 0))
    clean, _ = aplicar_motor_a_perfil(clean)
    return clean


def split_profile_layers(profile: Optional[Dict[str, Any]]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Separa la memoria de sesión en (perfil_usuario_persistente, caso_actual) para inyección y UI."""
    src = profile if isinstance(profile, dict) else {}
    perfil_usuario = {k: src.get(k) for k in sorted(USER_PROFILE_KEYS) if k in DEFAULT_SESSION_PROFILE}
    caso_actual = {
        k: src.get(k)
        for k in sorted(CASE_ONLY_KEYS)
        if k in DEFAULT_SESSION_PROFILE and k != "case_start_idx"
    }
    return perfil_usuario, caso_actual


INTERNAL_KB_PATH_REPLACEMENTS = (
    (
        re.compile(r"(?:knowledge_base/)?04_Datos_Volatiles_y_CCAA/02_municipios_zona_tensionada\.md", re.IGNORECASE),
        "Resoluciones autonómicas de declaración de zonas de mercado residencial tensionado (BOE / MIVAU)",
    ),
    (
        re.compile(r"(?:knowledge_base/)?04_Datos_Volatiles_y_CCAA/01_IRAV_Zonas_Tensionadas_y_Fianzas_CCAA\.md", re.IGNORECASE),
        "Normativa estatal de IRAV (INE), Ley 12/2023 y normativa autonómica de depósito de fianzas",
    ),
    (
        re.compile(r"(?:knowledge_base/)?06_Estrategia_Inversion_y_Mercado/04_reglas_financiacion_y_apalancamiento\.md", re.IGNORECASE),
        "Criterios bancarios habituales de financiación en España (DTI, LTV y CIRBE)",
    ),
    (
        re.compile(r"(?:knowledge_base/)?06_Estrategia_Inversion_y_Mercado/03_framework_estrategia_inmobiliaria\.md", re.IGNORECASE),
        "Criterios y métricas habituales de análisis de inversión inmobiliaria",
    ),
    (
        re.compile(r"(?:knowledge_base/)?06_Estrategia_Inversion_y_Mercado/02_tabla_itp_y_gastos_compra_ccaa\.md", re.IGNORECASE),
        "Normativa autonómica del ITP y AJD vigente",
    ),
    (
        re.compile(r"(?:knowledge_base/)?06_Estrategia_Inversion_y_Mercado/01_guia_calculo_irpf_alquiler\.md", re.IGNORECASE),
        "Ley 35/2006 del IRPF, Reglamento del IRPF (RD 439/2007) y doctrina DGT",
    ),
    (
        re.compile(r"(?:knowledge_base/)?0[1-6]_[A-Za-z0-9_]+/[A-Za-z0-9_.-]+\.(?:md|txt|pdf)", re.IGNORECASE),
        "Normativa y criterios técnicos vigentes en España",
    ),
)


def _strip_model_internal_leak(text: str) -> str:
    """Red de seguridad: elimina trazas crudas `tool_code ... thought ...` si Gemini llegara a filtrarlas en texto."""
    if not text:
        return text
    if not re.search(r"\btool_code\b|\bthought\s+(?:The user|I need|I will|Let's|First,)", text):
        return text
    # Eliminar tool_code print(...) incluso con paréntesis anidados como print(google_search.search(queries=[...]))
    cleaned = re.sub(r"(?is)\btool_code\s+print\([^\n]*\)\s*", "", text)
    if re.search(r"(?i)^\s*thought\b", cleaned):
        # Localizar el inicio real de la respuesta en español tras el bloque interno `thought ...`
        m_es = re.search(
            r"(?:(?:\.|!|\?|\n)\s*)(?=(?:¡?(?:Aquí|Hola|Entiendo|Gracias|Según|Basándonos|Para\s+poder|En\s+los|En\s+cuanto|Respecto|Sí,|No,|Como\s+Asesor|El\s+artículo|La\s+normativa|Terrassa)|#{1,3}\s))",
            cleaned,
        )
        if m_es:
            cleaned = cleaned[m_es.end():].lstrip()
        else:
            cleaned = re.sub(r"(?is)^\s*thought\b.*?(?:\n\n|\Z)", "", cleaned, count=1).lstrip()
    cleaned = re.sub(r"(?im)^(?:tool_code|thought)\b[^\n]*\n?", "", cleaned)
    return cleaned.strip()


def _sanitize_internal_references(text: str) -> str:
    """Elimina cualquier fuga accidental de rutas/ficheros internos .md o trazas internas tool_code/thought."""
    if not text:
        return text
    cleaned = _strip_model_internal_leak(text)
    for pattern, replacement in INTERNAL_KB_PATH_REPLACEMENTS:
        cleaned = pattern.sub(replacement, cleaned)
    return cleaned.strip()


def _is_truncated_by_max_tokens(response) -> bool:
    """Detecta de forma determinista si Gemini cortó la respuesta por alcanzar max_output_tokens."""
    try:
        candidates = getattr(response, "candidates", None) or []
        if not candidates:
            return False
        fin = str(getattr(candidates[0], "finish_reason", "") or "").upper()
        return "MAX_TOKENS" in fin
    except Exception:
        return False


def _extract_clean_response_text(response) -> str:
    """
    Extrae únicamente el texto visible para el usuario de la respuesta de Gemini,
    descartando partes internas (`thought=True`, `executable_code`, `code_execution_result`)
    y evitando duplicados completos si el modelo emite un borrador y una versión final tras Grounding.
    """
    try:
        candidates = getattr(response, "candidates", None) or []
        if candidates:
            content = getattr(candidates[0], "content", None)
            parts = getattr(content, "parts", None) or []
            visible_parts: List[str] = []
            for part in parts:
                if getattr(part, "thought", False):
                    continue
                if getattr(part, "executable_code", None) is not None:
                    continue
                if getattr(part, "code_execution_result", None) is not None:
                    continue
                part_text = getattr(part, "text", None)
                if part_text and part_text.strip():
                    visible_parts.append(part_text.strip())
            if len(visible_parts) >= 2:
                # Si Gemini devolvió 2 respuestas completas duplicadas (ambas con aviso legal), conservar la última (ya contrastada)
                with_disclaimer = [p for p in visible_parts if "Orientación jurídica, fiscal y financiera" in p]
                if len(with_disclaimer) >= 2:
                    return with_disclaimer[-1]
            if visible_parts:
                return "\n\n".join(visible_parts).strip()
    except Exception:
        pass
    return (getattr(response, "text", None) or "").strip()


def _to_optional_int(val: Any) -> Optional[int]:
    if val is None or isinstance(val, bool):
        return None
    try:
        num = int(float(str(val).replace(".", "").replace(",", ".").strip()))
        return num if num >= 0 else None
    except (ValueError, TypeError):
        return None


def _to_optional_float(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    try:
        s = str(val).strip().lower().replace("m2", "").replace("m²", "").strip()
        # Manejar formato español "1.500" o "1.500,5"
        if "." in s and "," in s:
            s = s.replace(".", "").replace(",", ".")
        elif "." in s and len(s.split(".")[-1]) == 3:
            s = s.replace(".", "")
        else:
            s = s.replace(",", ".")
        num = float(s)
        return num if num >= 0 else None
    except (ValueError, TypeError):
        return None


def evaluar_calificacion_legal(profile: Dict[str, Any]) -> Dict[str, Any]:
    """
    Motor determinista de calificación legal (Art. 3.k Ley 12/2023 + 5 arquetipos).
    Calcula SIEMPRE con precisión matemática:
      - gran_tenedor: True | False | None (nunca False sin confirmar todos los umbrales aplicables)
      - arquetipo_detectado: calculado estrictamente desde hechos confirmados
      - datos_faltantes_gran_tenedor: lista exacta de datos pendientes para poder calificar
      - datos_faltantes_arquetipo: lista exacta de datos pendientes para cerrar arquetipo
      - avisos_legales: alertas obligatorias (ej. copropiedad/proindiviso, umbral autonómico)
    """
    titularidad = profile.get("titularidad")
    no_residente = profile.get("no_residente")
    zona_tensionada = profile.get("zona_tensionada")
    ccaa_inmueble_norm = _normalize_search_text(str(profile.get("ubicacion_inmueble_ccaa") or ""))
    viv_total = _to_optional_int(profile.get("viviendas_total_espana"))
    viv_zt = _to_optional_int(profile.get("viviendas_en_zona_tensionada"))
    sup_m2 = _to_optional_float(profile.get("superficie_residencial_m2"))
    supera_1500 = profile.get("supera_1500_m2")
    tiene_copropiedad = profile.get("tiene_copropiedad")
    objetivo_inversor = profile.get("objetivo_inversor")

    # Sincronizar supera_1500_m2 si tenemos m2 numéricos exactos
    if sup_m2 is not None:
        supera_1500 = sup_m2 > 1500.0

    # --- 1. Evaluación determinista de GRAN TENEDOR (Art. 3.k Ley 12/2023) ---
    es_gt: Optional[bool] = None
    motivos_gt: List[str] = []
    faltan_gt: List[str] = []
    avisos: List[str] = []

    # Cualquier criterio positivo basta para confirmar Gran Tenedor = True
    if viv_total is not None and viv_total > 10:
        es_gt = True
        motivos_gt.append(f"Titular de {viv_total} viviendas residenciales en España (>10 inmuebles, Art. 3.k Ley 12/2023).")
    if supera_1500 is True:
        es_gt = True
        detalle_m2 = f" ({sup_m2:g} m²)" if sup_m2 is not None else ""
        motivos_gt.append(f"Superficie construida residencial superior a 1.500 m² en España{detalle_m2} (Art. 3.k Ley 12/2023).")
    if zona_tensionada is True and viv_zt is not None and viv_zt >= 5:
        es_gt = True
        motivos_gt.append(f"Titular de {viv_zt} viviendas residenciales en la misma zona tensionada (umbral autonómico >=5).")

    # Si aún no es True, comprobar si están TODOS los umbrales confirmados para poder descartar (False)
    if es_gt is None:
        if viv_total is None:
            faltan_gt.append(
                "Número total de inmuebles urbanos de uso residencial en TODA España "
                "(incluyendo vivienda habitual, alquiler tradicional, viviendas turísticas y pisos por habitaciones; "
                "excluyendo garajes, trasteros y locales)"
            )
        if supera_1500 is None:
            faltan_gt.append(
                "Confirmar si la superficie construida total de uso residencial en toda España supera los 1.500 m² "
                "(excluyendo garajes, trasteros y locales)"
            )
        if zona_tensionada is True:
            # Si ya sabemos que tiene <5 viviendas en TODA España, es matemáticamente imposible tener >=5 en zona tensionada
            if viv_zt is None and (viv_total is None or viv_total >= 5):
                faltan_gt.append(
                    "Número de viviendas residenciales situadas dentro de esa misma zona tensionada (umbral autonómico de 5)"
                )

        if not faltan_gt:
            es_gt = False
            motivos_gt.append(
                f"Confirmado No Gran Tenedor (Pequeño Tenedor): {viv_total} viviendas residenciales en España (<=10), "
                "<=1.500 m² construidos residenciales y por debajo del umbral de zona tensionada."
            )

    if tiene_copropiedad is True:
        avisos.append(
            "COPROPIEDAD/PROINDIVISO DETECTADO: para los 1.500 m² computa la superficie proporcional a su cuota; "
            "para el número de inmuebles existe litigiosidad y disparidad de criterios entre Audiencias Provinciales y CCAA."
        )
    if zona_tensionada is True and ccaa_inmueble_norm and ccaa_inmueble_norm not in CCAA_UMBRAL_5_ZONA_TENSIONADA:
        avisos.append(
            "Verificar en la resolución autonómica de la zona tensionada si la CCAA rebajó el umbral de gran tenedor a 5 viviendas."
        )

    # --- 2. Evaluación determinista de ARQUETIPO ---
    arquetipo: Optional[str] = None
    faltan_arquetipo: List[str] = []

    if no_residente is True:
        arquetipo = "inversor_no_residente"
    elif titularidad == "persona_juridica":
        arquetipo = "sociedad_inmobiliaria"
    elif titularidad == "persona_fisica":
        if no_residente is None:
            faltan_arquetipo.append("Confirmar si es residente fiscal en España o no residente (extranjero)")
        if es_gt is None:
            faltan_arquetipo.extend(faltan_gt)
        elif no_residente is False:
            if es_gt is True:
                arquetipo = "gran_tenedor_particular"
            else:
                # Pequeño tenedor persona física residente en España
                if objetivo_inversor is True:
                    arquetipo = "inversor_crecimiento"
                elif viv_total is not None and viv_total <= 2:
                    arquetipo = "propietario_particular"
                else:
                    arquetipo = "inversor_crecimiento"
    else:
        faltan_arquetipo.append("Confirmar titularidad (persona física, sociedad/SL o comunidad de bienes)")
        if no_residente is None:
            faltan_arquetipo.append("Confirmar si es residente fiscal en España o no residente")

    return {
        "gran_tenedor": es_gt,
        "arquetipo_detectado": arquetipo,
        "supera_1500_m2": supera_1500,
        "motivos_gran_tenedor": motivos_gt,
        "datos_faltantes_gran_tenedor": faltan_gt,
        "datos_faltantes_arquetipo": faltan_arquetipo,
        "avisos_legales": avisos,
    }


def aplicar_motor_a_perfil(profile: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Normaliza tipos numéricos en el perfil, ejecuta el motor determinista y sincroniza los campos derivados."""
    clean = get_default_session_profile()
    if isinstance(profile, dict):
        for k in ALLOWED_PROFILE_KEYS:
            if k in profile and profile[k] is not None:
                clean[k] = list(profile[k]) if isinstance(profile[k], list) else profile[k]
        # Retrocompatibilidad: mapear antiguo hechos_clave a hechos_caso
        if profile.get("hechos_clave") and not clean.get("hechos_caso"):
            clean["hechos_caso"] = list(profile["hechos_clave"])

    clean["viviendas_total_espana"] = _to_optional_int(clean.get("viviendas_total_espana"))
    clean["viviendas_en_zona_tensionada"] = _to_optional_int(clean.get("viviendas_en_zona_tensionada"))
    clean["superficie_residencial_m2"] = _to_optional_float(clean.get("superficie_residencial_m2"))
    clean["case_start_idx"] = max(0, int(clean.get("case_start_idx") or 0))

    eval_result = evaluar_calificacion_legal(clean)
    clean["gran_tenedor"] = eval_result["gran_tenedor"]
    clean["arquetipo_detectado"] = eval_result["arquetipo_detectado"]
    clean["supera_1500_m2"] = eval_result["supera_1500_m2"]
    return clean, eval_result


def _extract_explicit_facts_from_user_text(
    user_text: str,
    profile: Dict[str, Any],
    active_specialists: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Respaldo determinista (cero asunciones): extrae SOLO datos explícitamente mencionados
    por el usuario en su mensaje si el modelo no emitió [PROFILE_UPDATE] en ese turno.
    """
    if not user_text:
        return profile

    updated = {k: (list(v) if isinstance(v, list) else v) for k, v in profile.items()}
    norm = _normalize_search_text(user_text)

    # 1. Municipios y CCAA explícitos (con estado oficial de zona tensionada)
    municipios_map = {
        "vallecas": ("Madrid (Vallecas)", "Comunidad de Madrid", False),
        "talavera de la reina": ("Talavera de la Reina", "Castilla-La Mancha", False),
        "talavera": ("Talavera de la Reina", "Castilla-La Mancha", False),
        "guadalajara": ("Guadalajara", "Castilla-La Mancha", False),
        "toledo": ("Toledo", "Castilla-La Mancha", False),
        "alcala de henares": ("Alcalá de Henares", "Comunidad de Madrid", False),
        "alcala": ("Alcalá de Henares", "Comunidad de Madrid", False),
        "terrassa": ("Terrassa", "Cataluña", True),
        "sabadell": ("Sabadell", "Cataluña", True),
        "barcelona": ("Barcelona", "Cataluña", True),
        "badalona": ("Badalona", "Cataluña", True),
        "hospitalet": ("L'Hospitalet de Llobregat", "Cataluña", True),
        "girona": ("Girona", "Cataluña", True),
        "tarragona": ("Tarragona", "Cataluña", True),
        "lleida": ("Lleida", "Cataluña", True),
        "pamplona": ("Pamplona", "Navarra", True),
        "donostia": ("Donostia / San Sebastián", "País Vasco", True),
        "san sebastian": ("Donostia / San Sebastián", "País Vasco", True),
        "bilbao": ("Bilbao", "País Vasco", True),
        "errenteria": ("Errenteria", "País Vasco", True),
        "a coruna": ("A Coruña", "Galicia", True),
        "valencia": ("Valencia", "Comunidad Valenciana", False),
        "alicante": ("Alicante", "Comunidad Valenciana", False),
        "sevilla": ("Sevilla", "Andalucía", False),
        "malaga": ("Málaga", "Andalucía", False),
        "zaragoza": ("Zaragoza", "Aragón", False),
        "murcia": ("Murcia", "Región de Murcia", False),
    }

    # Distinguir "vivo en X" / "residente fiscal en X" (residencia fiscal) vs ubicación del inmueble
    res_match = re.search(r"\b(?:vivo|resido|(?:soy\s+)?residente(?:\s+fiscal)?)\s+en\s+([a-z\s]{3,30})", norm)
    if res_match and not updated.get("residencia_fiscal_ccaa"):
        lugar_res = res_match.group(1).strip()
        if any(w in lugar_res for w in ("extranjero", "fuera de espana", "londres", "francia", "alemania", "eeuu", "suiza", "dubai")):
            updated["no_residente"] = True
            updated["residencia_fiscal_ccaa"] = "Extranjero"
        elif "madrid" in lugar_res:
            updated["residencia_fiscal_ccaa"] = "Comunidad de Madrid"
            updated["no_residente"] = False
        elif "cataluna" in lugar_res or "barcelona" in lugar_res:
            updated["residencia_fiscal_ccaa"] = "Cataluña"
            updated["no_residente"] = False
        elif "valencia" in lugar_res:
            updated["residencia_fiscal_ccaa"] = "Comunidad Valenciana"
            updated["no_residente"] = False
        elif "andalucia" in lugar_res or "sevilla" in lugar_res or "malaga" in lugar_res:
            updated["residencia_fiscal_ccaa"] = "Andalucía"
            updated["no_residente"] = False

    if "no residente" in norm or "vivo fuera de espana" in norm or "resido fuera de espana" in norm:
        updated["no_residente"] = True
    elif "residente en espana" in norm or "residente fiscal en espana" in norm:
        updated["no_residente"] = False

    # Detectar todos los municipios distintos mencionados: solo fijar municipio_inmueble si analiza UN único municipio
    matched_munis = []
    seen_muni_names = set()
    for kw, (muni, ccaa, zt) in municipios_map.items():
        if re.search(rf"\b{re.escape(kw)}\b", norm):
            if res_match and kw in res_match.group(1) and not re.search(rf"(?:piso|vivienda|inmueble|comprar|alquilar).{{0,35}}\b{re.escape(kw)}\b", norm):
                continue
            if muni not in seen_muni_names:
                seen_muni_names.add(muni)
                matched_munis.append((muni, ccaa, zt))

    if len(matched_munis) == 1:
        muni, ccaa, zt = matched_munis[0]
        updated["municipio_inmueble"] = muni
        updated["ubicacion_inmueble_ccaa"] = ccaa
        updated["zona_tensionada"] = zt
    elif len(matched_munis) == 0 and not updated.get("ubicacion_inmueble_ccaa") and re.search(r"(?:piso|vivienda|inmueble|comprar|alquilar).{0,35}\bmadrid\b", norm):
        updated["municipio_inmueble"] = "Madrid"
        updated["ubicacion_inmueble_ccaa"] = "Comunidad de Madrid"
        updated["zona_tensionada"] = False

    # 2. Modalidad de alquiler explícita (evitar fijarla si el usuario solo compara tradicional vs habitaciones)
    is_comparing_modalities = bool(
        re.search(r"\btradicional\b", norm) and re.search(r"\bhabitacion(?:es)?\b", norm)
    )
    if not is_comparing_modalities:
        if re.search(r"\b(?:alquiler\s+(?:por|de)\s+habitacion(?:es)?|alquilar\s+por\s+habitacion(?:es)?)\b", norm):
            updated["modalidad_alquiler"] = "habitaciones"
        elif "vivienda habitual" in norm and "habitacion" not in norm:
            updated["modalidad_alquiler"] = "vivienda_habitual"
        elif "alquiler de temporada" in norm or "alquiler temporal" in norm:
            updated["modalidad_alquiler"] = "temporada"
        elif re.search(r"\blocal(?:es)?\s+comercial", norm):
            updated["modalidad_alquiler"] = "local"

    # 3. Titularidad explícita (solo si el usuario la declara)
    if any(p in norm for p in ("persona fisica", "a titulo personal", "como particular", "a mi nombre")):
        updated["titularidad"] = "persona_fisica"
    elif any(p in norm for p in ("persona juridica", "a traves de una sl", "mediante una sl", "como sl", "mi sociedad", "una sociedad limitada", "empresa sl")):
        updated["titularidad"] = "persona_juridica"
    elif "comunidad de bienes" in norm:
        updated["titularidad"] = "comunidad_bienes"

    # 4. Datos atómicos de cartera, m² y copropiedad (SOLO si el usuario los declara explícitamente)
    if active_specialists != ["operativa_gestion"] and any(
        p in norm for p in ("invertir", "inversion", "prestamo personal", "roce", "rentabilidad", "otro piso", "segundo piso", "comprar un piso", "comprar vivienda")
    ):
        updated["objetivo_inversor"] = True

    if any(p in norm for p in ("proindiviso", "copropiedad", "heredado con", "herencia con", "al 50%", "al 50 %", "con mi hermano", "con mis hermanos", "a medias con")):
        updated["tiene_copropiedad"] = True

    # Superficie explícita en m² o confirmación explícita sobre 1.500 m²
    if re.search(r"no\s+(?:supero|llego|alcanzo|paso).{0,20}1\.?500\s*m", norm) or re.search(r"menos\s+de\s+1\.?500\s*m", norm):
        updated["supera_1500_m2"] = False
    elif re.search(r"(?:supero|mas\s+de|paso\s+de|encima\s+de)\s+1\.?500\s*m", norm):
        updated["supera_1500_m2"] = True
    else:
        m2_match = re.search(
            r"(?:total(?:es)?|suma(?:n)?|tengo|superficie).{0,25}?(?<!\d)(?<!\d\.)(\d{1,2}\.\d{3}|\d{2,5})\s*(?:m2\b|m²|metros\b)",
            norm,
        )
        if m2_match:
            parsed_m2 = _to_optional_float(m2_match.group(1))
            if parsed_m2 is not None:
                updated["superficie_residencial_m2"] = parsed_m2

    # Número explícito total de viviendas en toda España (solo si queda claro que es el total)
    viv_total_match = re.search(
        r"(?:en\s+total|en\s+toda\s+espana|en\s+espana).{0,25}\b(\d{1,3})\s*(?:viviendas?|pisos?|inmuebles?)\b"
        r"|\b(\d{1,3})\s*(?:viviendas?|pisos?|inmuebles?)\s*(?:residenciales\s*)?(?:en\s+total|en\s+toda\s+espana|en\s+espana)\b"
        r"|(?:solo\s+tengo|unicamente\s+tengo)\s+(?:esta|una|1)\s+(?:vivienda|piso)\b",
        norm,
    )
    if viv_total_match:
        num_str = viv_total_match.group(1) or viv_total_match.group(2)
        if num_str:
            updated["viviendas_total_espana"] = _to_optional_int(num_str)
        elif "solo tengo" in viv_total_match.group(0) or "unicamente tengo" in viv_total_match.group(0):
            updated["viviendas_total_espana"] = 1

    # Recalcular siempre gran_tenedor y arquetipo_detectado de forma 100 % determinista
    updated, _ = aplicar_motor_a_perfil(updated)
    return updated


def _extract_simulator_block(raw_text: str) -> Tuple[str, Optional[Dict[str, Any]]]:
    """
    Extrae el bloque oculto [SIMULATOR]{...}[/SIMULATOR] (o [SIMULATOR]{...} sin cierre)
    para alimentar el simulador interactivo con barras deslizantes, eliminándolo del texto visible.
    """
    if not raw_text or "[SIMULATOR]" not in raw_text:
        return raw_text, None

    sim_data: Optional[Dict[str, Any]] = None
    # 1. Intentar formato cerrado [SIMULATOR]...[/SIMULATOR]
    m_closed = re.search(r"(?:```(?:json)?\s*)?\[SIMULATOR\]\s*(.*?)\s*\[/SIMULATOR\](?:\s*```)?", raw_text, flags=re.DOTALL)
    if m_closed:
        inner = m_closed.group(1).strip()
        cleaned = (raw_text[:m_closed.start()].rstrip() + "\n\n" + raw_text[m_closed.end():].lstrip()).strip()
    else:
        idx = raw_text.find("[SIMULATOR]")
        inner = raw_text[idx + len("[SIMULATOR]"):].strip()
        cleaned = raw_text[:idx].rstrip()

    inner_clean = inner.replace("```json", "").replace("```", "").strip()
    brace = inner_clean.find("{")
    if brace != -1:
        try:
            obj, end_pos = json.JSONDecoder().raw_decode(inner_clean[brace:])
            if isinstance(obj, dict) and any(k in obj for k in ("precio_compra", "renta_mensual", "ltv_pct")):
                sim_data = obj
            if not m_closed:
                tail = inner_clean[brace + end_pos:].strip()
                if tail:
                    cleaned = f"{cleaned}\n\n{tail}".strip()
        except Exception as e:
            print(f"No se pudo parsear [SIMULATOR]: {e}")

    cleaned = re.sub(r'(?:\r?\n\s*`{1,3}\s*)+$', '', cleaned).strip()
    return cleaned, sim_data


def _extract_and_merge_profile(raw_text: str, current_profile: Optional[Dict[str, Any]] = None) -> tuple:
    """
    Extrae el bloque oculto [PROFILE_UPDATE] {...} de la respuesta del modelo,
    lo elimina del texto visible, fusiona los campos atómicos confirmados y
    recalcula SIEMPRE `gran_tenedor` y `arquetipo_detectado` mediante el motor determinista.
    """
    merged = get_default_session_profile()
    if isinstance(current_profile, dict):
        for k in ALLOWED_PROFILE_KEYS:
            if k in current_profile and current_profile[k] is not None:
                merged[k] = list(current_profile[k]) if isinstance(current_profile[k], list) else current_profile[k]

    if not raw_text or "[PROFILE_UPDATE]" not in raw_text:
        merged, _ = aplicar_motor_a_perfil(merged)
        return raw_text, merged

    idx = raw_text.find("[PROFILE_UPDATE]")
    before = raw_text[:idx]
    after = raw_text[idx + len("[PROFILE_UPDATE]"):]

    # Limpiar backticks o bloques markdown residuales inmediatamente antes de [PROFILE_UPDATE]
    before = re.sub(r'(?:\r?\n)?`{1,3}(?:json|markdown|md|text)?\s*$', '', before.rstrip())

    # Limpiar posible bloque markdown ```json ... ``` inmediatamente después de la etiqueta
    after_stripped = after.lstrip()
    parse_src = after_stripped
    if after_stripped.startswith("```"):
        newline_pos = after_stripped.find("\n")
        if newline_pos != -1:
            parse_src = after_stripped[newline_pos + 1:]
    elif after_stripped.startswith("`"):
        parse_src = after_stripped.lstrip("`").lstrip()

    brace_idx = parse_src.find("{")
    if brace_idx != -1:
        try:
            decoder = json.JSONDecoder()
            update_obj, end_pos = decoder.raw_decode(parse_src[brace_idx:])
            if isinstance(update_obj, dict):
                # Si el modelo señala cambio de caso, reiniciar la Capa 2 preservando especialistas_activos de este turno
                if update_obj.get("reset_caso") is True:
                    saved_specs = list(merged.get("especialistas_activos") or [])
                    merged = reset_case_state(merged, case_start_idx=merged.get("case_start_idx", 0))
                    merged["especialistas_activos"] = saved_specs

                for k, v in update_obj.items():
                    if k == "reset_caso" or v is None:
                        continue
                    # Mapear hechos_clave (formato antiguo) -> hechos_caso (Capa 2, se limpia al cambiar de caso)
                    target_key = "hechos_caso" if k == "hechos_clave" else k
                    if target_key not in ALLOWED_PROFILE_KEYS:
                        continue
                    # Los campos derivados los calcula EXCLUSIVAMENTE el motor determinista
                    if target_key in ENGINE_DERIVED_KEYS or target_key in ("especialistas_activos", "case_start_idx"):
                        continue
                    if target_key in ("hechos_caso", "hechos_perfil"):
                        if isinstance(v, list):
                            existing = list(merged.get(target_key) or [])
                            for fact in v:
                                fact_str = str(fact).strip()
                                if fact_str and fact_str not in existing:
                                    existing.append(fact_str)
                            merged[target_key] = existing[-10:]
                    else:
                        if isinstance(v, str) and not v.strip():
                            continue
                        merged[target_key] = v

            # Conservar cualquier texto posterior al bloque JSON (ej. [RESOURCES] si venía después), limpiando backticks sueltos
            remainder = parse_src[brace_idx + end_pos:].lstrip()
            remainder = re.sub(r'^`{1,3}\s*', '', remainder)
            remainder = re.sub(r'\s*`{1,3}\s*$', '', remainder).strip()
            cleaned_text = f"{before.rstrip()}\n\n{remainder}".strip() if remainder else before.strip()
            cleaned_text = re.sub(r'(?:\r?\n\s*`{1,3}\s*)+$', '', cleaned_text).strip()
            merged, _ = aplicar_motor_a_perfil(merged)
            return cleaned_text, merged
        except Exception as e:
            print(f"No se pudo parsear [PROFILE_UPDATE]: {e}")

    # Si no había JSON válido, eliminar igualmente la etiqueta y backticks residuales para no ensuciar el chat
    cleaned_fallback = re.sub(r'(?:\r?\n\s*`{1,3}\s*)+$', '', before.strip()).strip()
    merged, _ = aplicar_motor_a_perfil(merged)
    return cleaned_fallback, merged


USER_CHALLENGE_TRIGGERS = (
    # Rechazo directo o cuestionamiento natural del usuario
    "desacuerdo", "no estoy de acuerdo", "eso no es asi", "no es asi",
    "te equivocas", "estas equivocado", "no es cierto", "no es verdad",
    "es falso", "no me cuadra", "dudo que", "estas seguro", "seguro?",
    "no creo que sea asi", "me parece que no", "estas mal", "es incorrecto",
    # Cita a terceros, fuentes externas o petición de prueba/contraste
    "me han dicho", "me dijeron", "mi asesor", "mi abogado", "mi gestor",
    "he leido que", "tengo entendido que", "estoy convencido", "me consta que",
    "en internet pone", "en otro sitio", "segun otro", "eso ha cambiado",
    "ya no es asi", "de donde sacas", "demuestramelo", "pruebamelo",
    "en mi experiencia", "en nuestra experiencia",
)

WEB_SEARCH_TRIGGERS = (
    # Doctrina, jurisprudencia y criterios interpretativos (DGT, TEAC, tribunales)
    "dgt", "consulta vinculante", "tributos", "teac", "tribunal supremo", "audiencia provincial",
    "sentencia", "jurisprudencia", "inspeccion", "criterio", "aeat", "hacienda", "desgravacion",
    "reduccion", "habitaciones",
    # Petición explícita de buscar/verificar fuentes o actualidad
    "busca", "buscar", "contrast", "verifica", "documentarte", "donde estas buscando",
    "cambio de criterio", "actualizado", "vigente hoy", "ultimo dato", "ultima consulta", "reciente",
    # Datos volátiles, municipales o regímenes no completos en knowledge_base/
    "ordenanza", "empadron", "habitabilidad", "licencia", "ayuntamiento", "turistic",
    "irav", "impuesto de sociedades", "impuesto sobre sociedades", "modelo 200",
    "modelo 210", "irnr", "no residente", "patrimonio", "edav", "deduccion autonomica",
    "tipo reducido", "bonificacion", "serpavi", "plusvalia", "iva ", "iva?",
    "vpo", "vivienda protegida", "proteccion oficial", "descalificacion", "descalificar",
    # Jerga especializada de inversión inmobiliaria, financiación y gestión
    "en paralelo", "hipotecas en paralelo", "flipping", "house hacking", "rent to rent",
    "rent-to-rent", "nuda propiedad", "pignoracion", "pignorar", "subrogacion",
    "novacion hipotecaria", "zazume", "alquiler seguro", "que es para ti", "que significa",
)


REAL_ESTATE_PORTAL_DOMAINS = (
    "idealista.com",
    "fotocasa.es",
    "habitaclia.com",
    "pisos.com",
    "yaencontre.com",
    "milanuncios.com",
    "wallapop.com",
    "indomio.es",
    "kyero.com",
    "servihabitat.com",
    "solvia.es",
    "haya.es",
    "alisedainmobiliaria.com",
    "badi.com",
    "spotahome.com",
    "tucasa.com",
    "enalquiler.com",
)


def _detectar_enlaces_externos(user_input: str) -> Dict[str, Any]:
    """
    Detecta URLs en el mensaje del usuario y determina si corresponden a portales inmobiliarios
    (Idealista, Fotocasa, Habitaclia, etc.) que bloquean el acceso automatizado y NO deben
    reconstruirse ni buscarse por riesgo grave de alucinación o mezcla con otro anuncio.
    """
    text = user_input or ""
    urls = re.findall(r"(?:https?://|www\.)[^\s<>\"'\)\]]+", text, flags=re.IGNORECASE)
    portal_urls: List[str] = []
    other_urls: List[str] = []
    for u in urls:
        u_low = u.lower()
        if any(dom in u_low for dom in REAL_ESTATE_PORTAL_DOMAINS):
            portal_urls.append(u)
        else:
            other_urls.append(u)

    # Comprobar si además del enlace el usuario copió datos concretos del inmueble (precio + superficie o varios datos)
    text_sin_urls = re.sub(r"(?:https?://|www\.)[^\s<>\"'\)\]]+", " ", text, flags=re.IGNORECASE)
    tiene_precio = bool(re.search(r"\b\d{2,3}(?:[\.,]\d{3})+\s*(?:€|eur|euros?)|\b\d{5,7}\s*(?:€|eur|euros?)", text_sin_urls, flags=re.IGNORECASE))
    tiene_superficie = bool(re.search(r"\b\d{2,4}\s*(?:m2|m²|metros)\b", text_sin_urls, flags=re.IGNORECASE))
    tiene_datos_copiados = bool(tiene_precio and tiene_superficie) or len(text_sin_urls.strip()) >= 220

    return {
        "urls": urls,
        "portal_urls": portal_urls,
        "other_urls": other_urls,
        "has_portal_url": bool(portal_urls),
        "has_other_url": bool(other_urls),
        "tiene_datos_copiados": tiene_datos_copiados,
    }


def _debe_activar_busqueda_web(
    user_input: str,
    history: Optional[list] = None,
    active_specialists: Optional[List[str]] = None,
) -> Tuple[bool, str]:
    """
    Estrategia Web-First inteligente:
    0. Salvaguarda anti-alucinación para enlaces de portales inmobiliarios (Idealista, Fotocasa, etc.)
       sin datos copiados: DESACTIVA búsqueda web para impedir mezclar datos de otro anuncio.
    1. Prioridad máxima ante retos/discrepancias del usuario (`reto_o_discrepancia_usuario`).
    2. Referencias doctrinales/legales explícitas (DGT, STS, SAP, TEAC), disparadores y preguntas conceptuales.
    3. Por defecto ACTIVA en cualquier consulta sustantiva (>=20 caracteres) de Derecho Inmobiliario,
       Fiscalidad o Inversión/Mercado (decretos recientes, leyes autonómicas como Cataluña Ley 11/2026,
       rentabilidades por provincia, jurisprudencia), desactivándola solo en saludos, respuestas cortas
       de triaje o consultas puramente operativas internas (Zazume/averías sin consulta normativa).
    """
    text = (user_input or "").strip()
    if len(text) < 6:
        return False, ""

    # 0. Si el usuario incluye cualquier URL (Idealista, Fotocasa, BOE, etc.), activar lectura web + UrlContext
    url_info = _detectar_enlaces_externos(text)
    if url_info["urls"]:
        return True, "lectura_url_con_url_context"

    norm = _normalize_search_text(text)

    # 1. Reto o desacuerdo del usuario (prioridad máxima para contrastar y no ser terco ni complaciente)
    for challenge in USER_CHALLENGE_TRIGGERS:
        if challenge in norm:
            return True, f"reto_o_discrepancia_usuario:{challenge.strip()}"

    if len(text) < 8:
        return False, ""

    # 2. Detectar código explícito de consulta DGT (ej. V2457-25) o referencia STS/SAP/BOE
    if re.search(r"\bv\d{3,4}-\d{2}\b", norm) or re.search(r"\b(?:sts|sap|stsj|teac)\b", norm):
        return True, "referencia_doctrina_o_jurisprudencia"

    # 3. Disparadores temáticos o de verificación
    for trigger in WEB_SEARCH_TRIGGERS:
        if trigger in norm:
            return True, f"disparador:{trigger.strip()}"

    # 4. Preguntas conceptuales / definición de jerga
    if is_conceptual_question(text):
        return True, "pregunta_conceptual"

    # 5. Estrategia Web-First en consultas sustantivas (no puramente operativas ni saludos triviales)
    if len(text) >= 20 and active_specialists != ["operativa_gestion"]:
        trivial_starts = ("hola", "buenas", "buenos dias", "gracias", "ok", "vale", "perfecto", "si,", "no,")
        if not (len(text) < 40 and norm.startswith(trivial_starts)):
            return True, "verificacion_web_abierta"

    return False, ""


def _extract_url_context_verification(
    response,
    expected_urls: List[str],
) -> Tuple[bool, List[Dict[str, str]]]:
    """
    Inspecciona `url_context_metadata` de Gemini para verificar de forma determinista
    si la URL exacta compartida por el usuario fue recuperada con éxito (URL_RETRIEVAL_STATUS_SUCCESS).
    Impide que el modelo alucine o mezcle datos de otro anuncio cuando el enlace falla o se bloquea.
    """
    verified = False
    sources: List[Dict[str, str]] = []
    if not expected_urls:
        return False, []

    expected_ids = []
    expected_domains = []
    for u in expected_urls:
        nums = re.findall(r"\d{6,}", u)
        if nums:
            expected_ids.append(nums[0])
        m_dom = re.search(r"https?://(?:www\.)?([^/\?]+)", u, flags=re.IGNORECASE)
        if m_dom:
            expected_domains.append(m_dom.group(1).lower())

    try:
        candidates = getattr(response, "candidates", None) or []
        if not candidates:
            return False, []
        ucm = getattr(candidates[0], "url_context_metadata", None)
        if not ucm:
            return False, []
        meta_list = getattr(ucm, "url_metadata", None) or []
        for item in meta_list:
            ret_url = (getattr(item, "retrieved_url", None) or "").strip()
            status_str = str(getattr(item, "url_retrieval_status", "") or "").upper()
            if "SUCCESS" not in status_str or not ret_url:
                continue
            ret_low = ret_url.lower()
            id_match = (not expected_ids) or any(eid in ret_low for eid in expected_ids)
            dom_match = (not expected_domains) or any(dom in ret_low for dom in expected_domains)
            if id_match and dom_match:
                verified = True
                sources.append({"title": f"Anuncio consultado ({ret_url.split('?')[0]})", "url": ret_url})
    except Exception:
        return False, []
    return verified, sources


def _extract_grounding_sources(response) -> List[Dict[str, str]]:
    """Extrae de forma segura las fuentes web verificadas devueltas por Google Search Grounding."""
    sources: List[Dict[str, str]] = []
    seen_urls = set()
    try:
        candidates = getattr(response, "candidates", None) or []
        if not candidates:
            return []
        gm = getattr(candidates[0], "grounding_metadata", None)
        if not gm:
            return []
        chunks = getattr(gm, "grounding_chunks", None) or []
        for chunk in chunks:
            web = getattr(chunk, "web", None)
            if not web:
                continue
            uri = (getattr(web, "uri", None) or "").strip()
            title = (getattr(web, "title", None) or uri).strip()
            if uri and uri not in seen_urls:
                seen_urls.add(uri)
                sources.append({"title": title, "url": uri})
            if len(sources) >= 5:
                break
    except Exception:
        return []
    return sources


def get_chat_response(
    history: list,
    user_input: str,
    system_instruction: str,
    knowledge_context: str = "",
    multimedia_index: Optional[list] = None,
    kb_folder: Optional[str] = None,
    ephemeral_doc: Optional[Dict[str, Any]] = None,
    session_profile: Optional[Dict[str, Any]] = None,
) -> dict:
    """
    Obtiene respuesta del chat de Gemini con:
      - Router determinista de 4 especialistas componibles (Opción A, 1 sola llamada API)
      - Memoria en 2 capas (`perfil_usuario` persistente vs `caso_actual` efímero)
      - Detector automático de cambio de caso con corte de historial anti-contaminación
      - Motor determinista de calificación legal + verificación web selectiva
    """
    current_profile, _ = aplicar_motor_a_perfil(session_profile or {})
    prev_specialists = list(current_profile.get("especialistas_activos") or [])
    prior_user_turns = sum(1 for m in (history or [])[:-1] if m.get("role") == "user")

    # 1. Detectar cambio de caso / asunto ANTES de extraer datos o heredar contexto previo
    turn_domain_scores = score_domains(user_input)
    case_switched, case_switch_reason = detect_case_switch(
        user_input=user_input,
        current_profile=current_profile,
        prev_specialists=prev_specialists,
        new_scores=turn_domain_scores,
        has_prior_turns=prior_user_turns > 0,
    )
    if case_switched:
        new_start_idx = max(0, len(history) - 1) if history else 0
        current_profile = reset_case_state(current_profile, case_start_idx=new_start_idx)

    # 2. Enrutar a 1 especialista principal (+ opcional 1 secundario en casos híbridos)
    routing = route_specialists(
        user_input=user_input,
        prev_specialists=None if case_switched else prev_specialists,
        case_switched=case_switched,
    )
    active_specialists = routing["active_ids"]
    specialists_badge = format_specialists_badge(active_specialists)
    conceptual_mode = bool(routing.get("conceptual"))
    if not conceptual_mode:
        current_profile["especialistas_activos"] = list(active_specialists)

    # 3. Incorporar hechos explícitos del mensaje actual ANTES de evaluar el motor para este turno
    current_profile = _extract_explicit_facts_from_user_text(
        user_input,
        current_profile,
        active_specialists=active_specialists,
    )
    current_profile, motor_eval = aplicar_motor_a_perfil(current_profile)

    client = init_gemini()
    if not client:
        return {
            "text": "Modo demostración: Configura tu API Key para chatear con Gemini real.",
            "recommendations": [],
            "documents": [],
            "web_sources": [],
            "updated_profile": current_profile,
            "specialists": active_specialists,
            "specialists_badge": specialists_badge,
            "case_switched": case_switched,
            "case_switch_reason": case_switch_reason,
        }
    
    # Selección inteligente de modelo en 3 niveles:
    # - Principal Pro: Gemini 3.1 Pro Preview (razonamiento profundo, tablas y legal/fiscal/inversión)
    # - Respaldo Pro estable (GA): Gemini 2.5 Pro
    # - Rápido estable (GA): Gemini 3.8 Flash (para operativa pura y respaldo final)
    model_pro = CLIENT_CONFIG.get("ai_model", "gemini-3.1-pro-preview")
    model_fallback = CLIENT_CONFIG.get("ai_model_fallback", "gemini-2.5-pro")
    model_fast = CLIENT_CONFIG.get("ai_model_fast", "gemini-3.8-flash")
    if active_specialists == ["operativa_gestion"]:
        model_name = model_fast
    else:
        model_name = model_pro
    
    # 4. Determinar si Gran Tenedor / 1.500 m² es realmente pertinente en ESTE turno
    norm_turn_text = _normalize_search_text(user_input or "")
    triggers_gt_ahora = (
        "gran tenedor", "desahucio", "impago", "sin pagar", "vulnerab",
        "serpavi", "zona tensionada", "conciliacion", "intermediacion",
        "patrimonio", "edav", "sociedad patrimonial",
    )
    if active_specialists == ["operativa_gestion"] or conceptual_mode:
        requiere_gt_ahora = False
    else:
        requiere_gt_ahora = bool(
            current_profile.get("zona_tensionada") is True
            or any(t in norm_turn_text for t in triggers_gt_ahora)
            or ("legal_arrendamientos" in active_specialists and ("1500" in norm_turn_text or "1.500" in norm_turn_text))
        )

    # 5. Serializar e inyectar el módulo de especialistas activos + memoria separada en 2 capas
    local_resources_str = json.dumps(multimedia_index, ensure_ascii=False) if multimedia_index else "No hay recursos locales disponibles."
    perfil_usuario_layer, caso_actual_layer = split_profile_layers(current_profile)
    perfil_for_prompt = dict(perfil_usuario_layer)
    if not requiere_gt_ahora:
        perfil_for_prompt.pop("gran_tenedor", None)
    user_profile_json_str = json.dumps(perfil_for_prompt, ensure_ascii=False, indent=2)
    case_state_json_str = json.dumps(caso_actual_layer, ensure_ascii=False, indent=2)
    specialist_prompt_str = build_specialist_prompt_section(active_specialists, conceptual=conceptual_mode)

    system_instruction = (
        system_instruction
        .replace("{multimedia_index_placeholder}", local_resources_str)
        .replace("{specialist_prompt_placeholder}", specialist_prompt_str)
        .replace("{session_user_profile_placeholder}", user_profile_json_str)
        .replace("{session_case_state_placeholder}", case_state_json_str)
        .replace("{session_profile_placeholder}", json.dumps(current_profile, ensure_ascii=False, indent=2))
    )
    if "<perfil_usuario_persistente>" not in system_instruction:
        system_instruction += (
            f"\n\n{specialist_prompt_str}\n\n"
            f"<perfil_usuario_persistente>\n{user_profile_json_str}\n</perfil_usuario_persistente>\n"
            f"<caso_actual_solo_esta_operacion>\n{case_state_json_str}\n</caso_actual_solo_esta_operacion>"
        )

    motor_eval["preguntar_gran_tenedor_ahora"] = requiere_gt_ahora
    motor_eval["especialistas_activos"] = active_specialists
    motor_eval["cambio_de_caso_detectado"] = case_switched
    motor_for_prompt = dict(motor_eval)
    if not requiere_gt_ahora:
        # Evitar inducir al modelo a mencionar 'gran/pequeño tenedor' en consultas donde no aplica (ej. IRPF o operativa)
        motor_for_prompt.pop("gran_tenedor", None)
        motor_for_prompt.pop("motivos_gran_tenedor", None)
        motor_for_prompt.pop("datos_faltantes_gran_tenedor", None)
    motor_json_str = json.dumps(motor_for_prompt, ensure_ascii=False, indent=2)

    if requiere_gt_ahora:
        regla_gt_turno = (
            "2. En ESTE turno SÍ puede afectar la condición de Gran Tenedor (zona tensionada, desahucio, vulnerabilidad o consulta expresa): "
            "si `gran_tenedor` es `null`, pregunta solo los datos que falten en `datos_faltantes_gran_tenedor` (incluyendo total en España y 1.500 m²) "
            "y NUNCA afirmes que es o no es gran tenedor hasta que el motor lo confirme."
        )
    else:
        regla_gt_turno = (
            "2. `preguntar_gran_tenedor_ahora` es `false`: **PROHIBIDO** preguntar en este turno por gran tenedor, por el número total de viviendas "
            "o por los 1.500 m², y **NO menciones ni discutas** si es gran o pequeño tenedor cuando no afecta a la consulta actual (ej. gastos deducibles en IRPF). "
            "NUNCA menciones 'completar tu perfil para la plataforma' ni insistas en cerrar un arquetipo interno."
        )

    case_switch_note = ""
    if case_switched:
        case_switch_note = (
            "\n5. **CAMBIO DE CASO DETECTADO AUTOMÁTICAMENTE:** El usuario ha abierto un asunto/inmueble NUEVO. "
            "Ignora por completo detalles de inmuebles anteriores (como seguros de hogar, gestores externos o modalidades previas). "
            "Trata este caso desde cero usando únicamente los hechos confirmados en este nuevo asunto."
        )

    motor_block = (
        "\n\n<estado_motor_calificacion_legal>\n"
        f"{motor_json_str}\n"
        "</estado_motor_calificacion_legal>\n"
        "REGLA VINCULANTE DEL MOTOR DE CALIFICACIÓN LEGAL:\n"
        "1. NUNCA contradigas el dictamen del motor (`gran_tenedor` y `arquetipo_detectado`).\n"
        f"{regla_gt_turno}\n"
        "3. Si `arquetipo_detectado` es `null`, NO inventes ni escribas un arquetipo en el 'Resumen de tu caso'.\n"
        "4. En `[PROFILE_UPDATE]`, reporta los DATOS ATÓMICOS confirmados por el usuario en texto plano SIN envolver el bloque en comillas invertidas (`) ni en bloques ```."
        f"{case_switch_note}"
    )

    # Reglas técnicas de búsqueda externa válidas para TODOS los ámbitos del asistente
    external_hint = (
        "\n\n[MECANISMO DE BÚSQUEDA EXTERNA DE VÍDEOS — TODOS LOS ÁMBITOS INMOBILIARIOS]\n"
        "- Nunca inventes URLs ni incluyas vídeos durante la Fase 1 (triaje).\n"
        "- En la Fase 3 (o si el usuario pide profundizar u oír a un especialista), puedes incluir al final el bloque `[RESOURCES]` con un JSON válido para cualquier ámbito del asistente en España: derecho de arrendamientos (LAU/LPH/LEC), fiscalidad inmobiliaria (IRPF/ITP/amortización), financiación e hipotecas (LCCI/CIRBE/DTI) o estrategia de inversión (rentabilidad/ROCE/mercado).\n"
        "- Si el vídeo trata sobre subidas de renta, prórrogas, alquiler temporal o alquiler de habitaciones, utiliza `\"url\": \"SEARCH_EXTERNAL_POST_OCT2026: <consulta en español>\"` para exigir vídeos publicados después de octubre de 2026.\n"
        "- Para el resto de temas (fiscalidad IRPF/ITP, hipotecas LCCI, financiación/CIRBE, inversión/ROCE, fianza, obras, comunidad), utiliza `\"url\": \"SEARCH_EXTERNAL: <consulta precisa en español>\"`.\n"
        "- Si no es necesario un vídeo o no existe ninguno actualizado, omite completamente el bloque `[RESOURCES]`."
    )

    # 6. Recortar historial ESTRICTAMENTE al caso activo (evita contaminación de casos anteriores en la misma sesión)
    case_start_idx = max(0, int(current_profile.get("case_start_idx") or 0))
    active_history = history[case_start_idx:] if history and case_start_idx < len(history) else (history or [])
    if not active_history or active_history[-1].get("role") != "user":
        active_history = [{"role": "user", "content": user_input}]

    # Construir historial estructurado para Gemini (Últimas 20 interacciones del CASO ACTIVO)
    contents = []
    expected_role = "user"
    for msg in active_history[-20:]:
        role = "user" if msg["role"] == "user" else "model"
        
        # Regla estricta de Gemini: Debe empezar por 'user' y alternar
        if role == expected_role:
            contents.append(
                types.Content(
                    role=role,
                    parts=[types.Part.from_text(text=msg["content"])]
                )
            )
            expected_role = "model" if role == "user" else "user"

    # Enriquecer la query de recuperación documental solo con el caso activo + perfil relevante
    case_keywords_parts = []
    for k in ("municipio_inmueble", "ubicacion_inmueble_ccaa", "modalidad_alquiler", "titularidad"):
        v = current_profile.get(k)
        if v is not None and not isinstance(v, bool):
            case_keywords_parts.append(str(v))
    if current_profile.get("hechos_caso"):
        case_keywords_parts.extend(current_profile["hechos_caso"][-4:])
    profile_keywords = " ".join(case_keywords_parts)

    # Inyectar documento temporal del usuario (solo en memoria para esta sesión; nunca persistido)
    ephemeral_doc_block = ""
    retrieval_query = f"{user_input or ''} {profile_keywords}".strip()
    if ephemeral_doc and not ephemeral_doc.get("error"):
        doc_name = ephemeral_doc.get("name", "documento_usuario")
        if ephemeral_doc.get("mode") == "text" and ephemeral_doc.get("text"):
            doc_text = ephemeral_doc["text"][:60000]
            ephemeral_doc_block = (
                f"\n\n<documento_usuario_solo_esta_sesion nombre=\"{doc_name}\">\n"
                f"{doc_text}\n"
                "</documento_usuario_solo_esta_sesion>\n"
                "NOTA: Este documento ha sido adjuntado por el usuario SOLO para esta conversación (no se almacena). "
                "Úsalo para extraer fechas, tipo de alquiler, ubicación y cláusulas exactas sin volver a preguntarle datos que ya aparezcan en él."
            )
            retrieval_query = f"{retrieval_query} {doc_text[:1500]}"
        elif ephemeral_doc.get("mode") == "binary" and ephemeral_doc.get("raw_bytes") and contents:
            # Adjuntar el archivo binario (PDF escaneado o foto) al último mensaje del usuario
            last_user_idx = next((i for i in range(len(contents) - 1, -1, -1) if contents[i].role == "user"), None)
            if last_user_idx is not None:
                contents[last_user_idx].parts.append(
                    types.Part.from_bytes(
                        data=ephemeral_doc["raw_bytes"],
                        mime_type=ephemeral_doc.get("mime_type", "application/pdf"),
                    )
                )
                ephemeral_doc_block = (
                    f"\n\nNOTA SOBRE ARCHIVO ADJUNTO ('{doc_name}'): El usuario ha adjuntado este documento/imagen "
                    "SOLO en memoria para esta conversación (no se almacena). Léelo directamente y extrae los datos "
                    "relevantes (fechas, cláusulas, importes, ubicación) sin pedir al usuario datos que ya figuren en el archivo."
                )
    
    resolved_kb_folder = kb_folder or CLIENT_CONFIG.get("knowledge_base_folder")
    priority_folders = get_priority_kb_folders(active_specialists)
    if resolved_kb_folder and os.path.exists(resolved_kb_folder):
        if active_specialists == ["operativa_gestion"]:
            # Consulta puramente operativa: no sobrecargar el contexto con toda la normativa LAU/IRPF
            contexto_seguro = retrieve_relevant_knowledge(
                resolved_kb_folder,
                retrieval_query,
                history=active_history,
                max_chars=18000,
                priority_folders=priority_folders,
            )
        else:
            contexto_seguro = retrieve_relevant_knowledge(
                resolved_kb_folder,
                retrieval_query,
                history=active_history,
                max_chars=130000,
                priority_folders=priority_folders,
            )
    else:
        contexto_seguro = knowledge_context[:130000] if knowledge_context else "No hay documentos cargados."

    fecha_hoy_str = datetime.datetime.now().strftime("%d/%m/%Y")
    fecha_block = (
        f"\n\n[FECHA ACTUAL DE REFERENCIA]\n"
        f"Hoy es {fecha_hoy_str}. Utiliza SIEMPRE esta fecha para verificar años transcurridos, "
        f"vencimientos de prórroga obligatoria (5 años persona física / 7 años persona jurídica) y plazos de preaviso.\n\n"
        "[ACTUALIZACIÓN OBLIGATORIA DE MEMORIA EN 2 CAPAS — INCLUIDA FASE 1]\n"
        "Al FINAL de tu respuesta (incluso en Fase 1), si el usuario ha confirmado datos concretos en ESTE turno, incluye:\n"
        "[PROFILE_UPDATE]\n"
        '{"campo_confirmado": "valor"}\n'
        "Reglas: (1) Incluye ÚNICAMENTE datos confirmados por el usuario o su documento (NUNCA asumas titularidad, tipo de préstamo ni gran_tenedor). "
        "(2) Guarda datos exclusivos de este inmueble (seguro, gestor, precio, reforma) en `hechos_caso`, NUNCA en `hechos_perfil`. "
        "(3) Si el usuario cambia de asunto/inmueble, incluye `\"reset_caso\": true`."
    )

    url_info = _detectar_enlaces_externos(user_input)
    has_valid_ephemeral_doc = bool(ephemeral_doc and not ephemeral_doc.get("error"))
    has_url_context_tool = bool(url_info["urls"] and hasattr(types, "UrlContext"))
    url_guardrail_block = ""
    if url_info["has_portal_url"]:
        portals_list = ", ".join(url_info["portal_urls"][:2])
        if has_url_context_tool:
            url_guardrail_block = (
                "\n\n<lectura_url_portal_inmobiliario_estricta>\n"
                f"El usuario ha compartido un enlace de portal inmobiliario ({portals_list}).\n"
                "REGLAS ESTRICTAS DE LECTURA VERIFICADA (PRIORIDAD MÁXIMA):\n"
                "1. Utiliza la herramienta `url_context` para abrir y leer directamente la URL EXACTA proporcionada por el usuario.\n"
                "2. Extrae y cita EXCLUSIVAMENTE los datos reales que aparezcan en esa URL exacta (ciudad, calle/zona, precio, m², habitaciones, baños, planta, ascensor, estado). Verifica que corresponden exactamente a ese enlace y NUNCA mezcles ni sustituyas con otro anuncio diferente.\n"
                "3. **PROHIBIDO** inventar campos que no aparezcan en la ficha (como IBI, comunidad, Valor de Referencia o reforma): indícalos claramente como no publicados y pregúntalos al usuario.\n"
                "4. Si `url_context` no logra leer esa URL exacta (anuncio borrado o bloqueado), dilo con total transparencia SIN inventar ni deducir ningún dato y pide captura de pantalla/PDF o el texto del anuncio.\n"
                "</lectura_url_portal_inmobiliario_estricta>"
            )
        elif not url_info["tiene_datos_copiados"] and not has_valid_ephemeral_doc:
            url_guardrail_block = (
                "\n\n<alerta_enlace_portal_inmobiliario_inaccesible>\n"
                f"El usuario ha compartido un enlace de portal inmobiliario ({portals_list}) SIN copiar los datos del anuncio ni adjuntar captura/PDF.\n"
                "NO puedes abrir el enlace; **PROHIBIDO** inventar ningún dato del inmueble. Pide captura/PDF o los datos del anuncio.\n"
                "</alerta_enlace_portal_inmobiliario_inaccesible>"
            )
    elif url_info["has_other_url"]:
        url_guardrail_block = (
            "\n\n<lectura_url_externa>\n"
            "El usuario incluyó una URL externa. Usa `url_context` para leer su contenido exacto; nunca inventes cifras, direcciones ni citas que no figuren verificadas en esa página.\n"
            "</lectura_url_externa>"
        )

    use_web_search, web_search_reason = _debe_activar_busqueda_web(
        user_input,
        active_history,
        active_specialists=active_specialists,
    )
    web_search_block = ""
    if use_web_search and hasattr(types, "GoogleSearch"):
        challenge_protocol = ""
        if web_search_reason.startswith("reto_o_discrepancia_usuario"):
            challenge_protocol = (
                "\n4. **PROTOCOLO ANTE RETO O DESACUERDO DEL USUARIO (NI TERCO NI COMPLACIENTE):**\n"
                "   - Contrasta activamente la afirmación en disputa con búsqueda web en fuentes oficiales Y con la normativa consolidada vigente antes de contestar.\n"
                "   - **Si el usuario tiene razón** (cambio de criterio reciente, excepción o matiz que omitimos): reconócelo de forma directa y transparente, corrige tu afirmación anterior y explica el criterio actualizado con su base oficial.\n"
                "   - **Si tu afirmación anterior era correcta y el usuario parte de un mito o norma derogada**: mantén el criterio con tacto y **refútalo claramente con el artículo exacto o resolución oficial**; NUNCA cedas ni le des la razón solo por complacerle.\n"
                "   - **Si existe controversia jurídica o fiscal real** (criterios dispares entre Audiencias o Hacienda): expón ambas posturas con honestidad."
            )
        web_search_block = (
            "\n\n[VERIFICACIÓN WEB EN VIVO ACTIVADA]\n"
            f"Motivo: `{web_search_reason}`. Tienes disponible la herramienta de búsqueda web (Google Search).\n"
            "REGLAS ESTRICTAS DE USO:\n"
            "1. Úsala ANTES de afirmar o negar categóricamente cualquier criterio interpretativo (consultas vinculantes DGT, TEAC, Tribunal Supremo, Audiencias Provinciales), "
            "ordenanza municipal (habitabilidad, empadronamiento, licencias), jerga o estrategia de inversión/financiación en España (ej. hipotecas en paralelo, pignoración, flipping), "
            "dato mensual actualizado (IRAV del INE, tipos reducidos autonómicos) o régimen no cubierto en la base documental (Impuesto sobre Sociedades, IRNR, Patrimonio).\n"
            "2. JERARQUÍA DE FUENTES: La normativa estatal consolidada (LAU vigente, RDL 29/2026, Ley 12/2023) prevalece SIEMPRE sobre blogs antiguos de internet. Prioriza fuentes oficiales (`boe.es`, `agenciatributaria.gob.es`, `petete.tributos.hacienda.gob.es`, `ine.es`, `mivau.gob.es`, `poderjudicial.es`, portales autonómicos/municipales).\n"
            "3. Nunca inventes códigos de consultas ni sentencias."
            f"{challenge_protocol}"
        )

    full_system_instruction = (
        f"{system_instruction}{motor_block}{url_guardrail_block}{web_search_block}{fecha_block}{external_hint}{ephemeral_doc_block}\n\n"
        f"Información de Contexto (Base Documental interna — NUNCA muestres nombres de archivos .md ni rutas de carpetas al usuario):\n{contexto_seguro}"
    )

    recent_user_context = " ".join(
        [user_input or ""] + [m.get("content", "") for m in active_history[-6:] if m.get("role") == "user"]
    )
    needs_post_oct_2026 = bool(requiere_video_post_oct_2026 and requiere_video_post_oct_2026(recent_user_context))
    
    try:
        gen_config_kwargs: Dict[str, Any] = {
            "system_instruction": full_system_instruction,
            "temperature": 0.2,
            "max_output_tokens": 16384,
        }
        # Activar UrlContext y/o Google Search Grounding con razonamiento limpio:
        # - Si hay URL de portal inmobiliario (Idealista, Fotocasa, etc.), pasamos UrlContext DEDICADO
        #   para que Gemini 3.1 Pro / 2.5 Pro abra SIEMPRE la ficha exacta (evitando que Search devuelva otro anuncio).
        # - Para el resto de consultas sustantivas, activamos GoogleSearch (+ UrlContext si hay otra URL).
        # - En Gemini 2.5/3.x Pro: `thinking_budget=1024` con tools (2048 sin tools).
        # - En Gemini 2.5 Flash con tools: `thinking_budget=0` (evita fugas `tool_code`/`thought`).
        is_pro_model = "pro" in str(model_name).lower()
        supports_thinking = any(tag in str(model_name).lower() for tag in ("2.5", "3.")) and hasattr(types, "ThinkingConfig")
        active_tools = []
        if has_url_context_tool and url_info["has_portal_url"]:
            active_tools.append(types.Tool(url_context=types.UrlContext()))
        else:
            if has_url_context_tool:
                active_tools.append(types.Tool(url_context=types.UrlContext()))
            if use_web_search and hasattr(types, "GoogleSearch"):
                active_tools.append(types.Tool(google_search=types.GoogleSearch()))

        if active_tools:
            gen_config_kwargs["tools"] = active_tools
            if supports_thinking:
                budget = 1024 if (is_pro_model or "3." in str(model_name).lower()) else 0
                gen_config_kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=budget)
        elif supports_thinking:
            gen_config_kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=2048)

        active_model_used = model_name
        fallback_chain = []
        if is_pro_model:
            for cand_m in (model_fallback, model_fast):
                if cand_m and cand_m != model_name and cand_m not in fallback_chain:
                    fallback_chain.append(cand_m)

        try:
            response = llamar_gemini_con_rotacion_y_reintento(
                model_name=model_name,
                contents=contents,
                config=types.GenerateContentConfig(**gen_config_kwargs)
            )
        except Exception as cfg_err:
            err_lower = str(cfg_err).lower()
            retried = False
            retry_kwargs = dict(gen_config_kwargs)
            if ("google_search" in err_lower or "url_context" in err_lower or "tool" in err_lower or "grounding" in err_lower) and "tools" in retry_kwargs:
                retry_kwargs.pop("tools", None)
                retried = True
            if "thinking" in err_lower and "thinking_config" in retry_kwargs:
                retry_kwargs.pop("thinking_config", None)
                retried = True

            response = None
            last_err = cfg_err
            if retried:
                try:
                    response = llamar_gemini_con_rotacion_y_reintento(
                        model_name=model_name,
                        contents=contents,
                        config=types.GenerateContentConfig(**retry_kwargs)
                    )
                    gen_config_kwargs = retry_kwargs
                except Exception as e2:
                    last_err = e2

            if response is None and fallback_chain:
                for fb_model in fallback_chain:
                    try:
                        print(f"⚠️ Fallback automático de {model_name} a {fb_model}: {str(last_err)[:90]}")
                        fb_kwargs = dict(gen_config_kwargs)
                        if "2.5-flash" in str(fb_model).lower() and active_tools and hasattr(types, "ThinkingConfig"):
                            fb_kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=0)
                        response = llamar_gemini_con_rotacion_y_reintento(
                            model_name=fb_model,
                            contents=contents,
                            config=types.GenerateContentConfig(**fb_kwargs)
                        )
                        active_model_used = fb_model
                        break
                    except Exception as fb_err:
                        last_err = fb_err

            if response is None:
                raise last_err

        raw_response = _extract_clean_response_text(response)
        web_sources = _extract_grounding_sources(response)

        # Protección anti-corte: si el modelo se detuvo por MAX_TOKENS, continuar automáticamente 1 vez sin repetir
        if raw_response and _is_truncated_by_max_tokens(response):
            try:
                cont_contents = list(contents) + [
                    types.Content(role="model", parts=[types.Part.from_text(text=raw_response)]),
                    types.Content(
                        role="user",
                        parts=[types.Part.from_text(
                            text="Tu respuesta anterior se cortó por límite de longitud. Continúa EXACTAMENTE desde la última palabra donde se quedó, completando tablas, conclusiones, siguiente paso y aviso legal sin repetir nada de lo ya escrito."
                        )],
                    ),
                ]
                cont_kwargs = {
                    "system_instruction": full_system_instruction,
                    "temperature": 0.2,
                    "max_output_tokens": 8192,
                }
                if any(tag in str(active_model_used).lower() for tag in ("2.5", "3.")) and hasattr(types, "ThinkingConfig"):
                    cont_kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=512)
                cont_resp = llamar_gemini_con_rotacion_y_reintento(
                    model_name=active_model_used,
                    contents=cont_contents,
                    config=types.GenerateContentConfig(**cont_kwargs),
                )
                cont_text = _extract_clean_response_text(cont_resp)
                if cont_text:
                    sep = "" if raw_response.endswith(("\n", " ")) else " "
                    raw_response = f"{raw_response}{sep}{cont_text}".strip()
            except Exception as cont_err:
                print(f"⚠️ No se pudo auto-continuar respuesta truncada: {cont_err}")

        # Verificación determinista post-respuesta para enlaces de portales inmobiliarios (Idealista, Fotocasa, etc.):
        # Si UrlContext recuperó el anuncio real (URL_RETRIEVAL_STATUS_SUCCESS), añadimos la fuente y seguimos.
        # Si falló/bloqueó y el usuario no pegó datos ni adjuntó captura/PDF, interceptamos para garantizar 0 alucinaciones.
        url_ctx_verified = False
        if url_info["has_portal_url"]:
            url_ctx_verified, url_ctx_sources = _extract_url_context_verification(response, url_info["portal_urls"])
            if url_ctx_sources:
                existing_urls = {s.get("url") for s in web_sources}
                web_sources = [s for s in url_ctx_sources if s.get("url") not in existing_urls] + web_sources

        # Red de seguridad anti-respuesta vacía (ej. respuesta transitoria con 0 partes en Grounding)
        if not raw_response:
            fallback_kwargs = dict(gen_config_kwargs)
            fallback_kwargs.pop("tools", None)
            if "2.5" in str(model_name) and hasattr(types, "ThinkingConfig"):
                fallback_kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=1024)
            response_fb = llamar_gemini_con_rotacion_y_reintento(
                model_name=model_name,
                contents=contents,
                config=types.GenerateContentConfig(**fallback_kwargs)
            )
            raw_response = _extract_clean_response_text(response_fb)
            web_sources = _extract_grounding_sources(response_fb) or web_sources
            url_ctx_verified = False

        if (
            url_info["has_portal_url"]
            and not url_ctx_verified
            and not url_info["tiene_datos_copiados"]
            and not has_valid_ephemeral_doc
        ):
            raw_response = (
                "No he podido recuperar en este momento el contenido exacto de ese enlace de portal inmobiliario "
                "(puede que el anuncio haya sido retirado o que el portal esté limitando temporalmente el acceso). "
                "Para evitar mezclar o adivinar datos de otro inmueble, prefiero no analizarlo a ciegas.\n\n"
                "Puedes pasármelo de cualquiera de estas dos formas para que lo estudiemos al detalle:\n"
                "1. **Sube una captura de pantalla o PDF del anuncio** con el botón de adjuntar.\n"
                "2. **Copia y pega aquí los datos clave** (precio, ciudad/barrio, m², habitaciones, planta/ascensor, estado/reforma, comunidad e IBI) "
                "y dime si comprarías al contado o con financiación.\n\n"
                "*Orientación jurídica, fiscal y financiera automatizada basada en la normativa española vigente. "
                "No sustituye el asesoramiento personalizado de un abogado colegiado, asesor fiscal o entidad financiera.*"
            )

        # 1. Extraer y fusionar actualización de perfil de sesión [PROFILE_UPDATE] y validar con motor determinista
        text_part, updated_profile = _extract_and_merge_profile(raw_response, current_profile)
        recommendations = []
        
        if "[RESOURCES]" in text_part:
            parts = text_part.split("[RESOURCES]", 1)
            text_part = parts[0].strip()
            try:
                json_str = parts[1].strip()

                # Limpieza de bloques de código Markdown si el modelo los añade
                if "```" in json_str:
                    json_str = json_str.replace("```json", "").replace("```", "").strip()

                # Buscar el inicio de la lista JSON y usar raw_decode para ignorar texto extra
                start_idx = json_str.find('[')
                if start_idx != -1:
                    json_data_str = json_str[start_idx:]
                    decoder = json.JSONDecoder()
                    initial_recs, _ = decoder.raw_decode(json_data_str)
                    
                    # Mapa rápido de recursos locales para validar fecha de publicación si aplica
                    local_by_url = {
                        item.get("full_url"): item
                        for item in (multimedia_index or [])
                        if isinstance(item, dict) and item.get("full_url")
                    }

                    # Procesar y expandir búsquedas externas
                    for rec in initial_recs:
                        url = rec.get("url", "")
                        if isinstance(url, str) and "SEARCH_EXTERNAL_POST_OCT2026:" in url:
                            query = url.split("SEARCH_EXTERNAL_POST_OCT2026:", 1)[1].strip()
                            external_results = (
                                buscar_youtube_externo(query, solo_post_oct_2026=True, contexto_consulta=recent_user_context)
                                if buscar_youtube_externo else None
                            )
                            if isinstance(external_results, list) and len(external_results) > 0:
                                recommendations.extend(external_results)
                        elif isinstance(url, str) and "SEARCH_EXTERNAL:" in url:
                            query = url.split("SEARCH_EXTERNAL:", 1)[1].strip()
                            # Aplicar filtro post-octubre 2026 solo si la consulta del vídeo toca esas materias reformadas
                            query_needs_post_oct = bool(
                                requiere_video_post_oct_2026 and requiere_video_post_oct_2026(query)
                            )
                            external_results = (
                                buscar_youtube_externo(
                                    query,
                                    solo_post_oct_2026=query_needs_post_oct,
                                    contexto_consulta=recent_user_context,
                                )
                                if buscar_youtube_externo else None
                            )
                            if isinstance(external_results, list) and len(external_results) > 0:
                                recommendations.extend(external_results)
                        else:
                            # Si el tema exige vídeo post-octubre 2026, validar fecha en recursos locales
                            if needs_post_oct_2026 and url in local_by_url:
                                fecha_pub = str(
                                    local_by_url[url].get("fecha_publicacion")
                                    or local_by_url[url].get("published_at")
                                    or ""
                                ).strip()
                                if not fecha_pub or fecha_pub[:10] < POST_OCT_2026_PREFIX:
                                    continue
                            recommendations.append(rec)
                else:
                    pass # No se encontró un array JSON válido
            except (json.JSONDecodeError, IndexError) as e:
                print(f"No se pudo parsear los recursos de la respuesta: {e}")
        
        # Extraer documentos descargables [DOCUMENT title="..."]...[/DOCUMENT] si los hay
        text_part, generated_docs = _extract_generated_documents(text_part)
        # Extraer bloque interactivo [SIMULATOR]{...}[/SIMULATOR] si el asistente incluyó simulación numérica
        text_part, simulator_data = _extract_simulator_block(text_part)
        # Sanear cualquier fuga accidental de rutas/archivos internos .md
        text_part = _sanitize_internal_references(text_part)

        return {
            "text": text_part,
            "recommendations": recommendations,
            "documents": generated_docs,
            "simulator": simulator_data,
            "web_sources": web_sources,
            "updated_profile": updated_profile,
            "specialists": active_specialists,
            "specialists_badge": specialists_badge,
            "case_switched": case_switched,
            "case_switch_reason": case_switch_reason,
        }
    except Exception as e:
        return {
            "text": f"⚠️ **Error inesperado:** `{e}`",
            "recommendations": [],
            "documents": [],
            "simulator": None,
            "web_sources": [],
            "updated_profile": current_profile,
            "specialists": active_specialists,
            "specialists_badge": specialists_badge,
            "case_switched": case_switched,
            "case_switch_reason": case_switch_reason,
        }

@st.cache_data(show_spinner=False, ttl=86400)
def generate_dynamic_roles(knowledge_context):
    """Genera roles/niveles jerárquicos basados en el contenido."""
    client = init_gemini()
    # Roles por defecto si falla la IA o no hay contenido
    default_roles = ["Principiante", "Intermedio", "Avanzado", "Experto"]
    
    if not client or not knowledge_context.strip():
        return default_roles

    model_name = CLIENT_CONFIG.get("ai_model_fast", "gemini-2.5-flash")
    
    prompt = f"""
    Analiza el siguiente contenido educativo y define 4 niveles o roles jerárquicos adecuados para un estudiante de este material.
    Los roles deben ser temáticos y específicos al contenido proporcionado.
    Deben ir de menor a mayor experiencia.
    
    CONTENIDO (Muestra):
    {knowledge_context[:12000]} 
    
    Responde ÚNICAMENTE con un JSON válido que sea una lista de 4 strings.
    Ejemplo: ["Aprendiz de Cocina", "Cocinero de Línea", "Sous Chef", "Chef Ejecutivo"]
    """
    
    try:
        response = llamar_gemini_con_rotacion_y_reintento(
            model_name=model_name,
            contents=prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json")
        )
        roles = json.loads(response.text)
        if isinstance(roles, list) and len(roles) > 0:
            return roles
        return default_roles
    except Exception as e:
        print(f"Error generando roles dinámicos: {e}")
        return default_roles

@st.cache_data(show_spinner=False, ttl=86400)
def generate_dynamic_topics(knowledge_context):
    """Genera temas de examen basados en el contenido."""
    client = init_gemini()
    default_topics = ["Conocimiento General"]
    
    if not client or not knowledge_context.strip():
        return default_topics

    model_name = CLIENT_CONFIG.get("ai_model_fast", "gemini-2.5-flash")
    sampled_context = _sample_knowledge_for_training(
        CLIENT_CONFIG.get("knowledge_base_folder"),
        knowledge_context,
        max_chars=24000,
    )
    
    prompt = f"""
    Analiza la siguiente documentación sobre derecho de arrendamientos urbanos, fiscalidad inmobiliaria (IRPF/ITP), financiación hipotecaria (LCCI/CIRBE) y estrategia de inversión inmobiliaria en España, y extrae una lista de 6 a 10 temas principales sobre los que se podría evaluar a propietarios, inversores o entidades.
    Los temas deben ser breves, descriptivos y cubrir diferentes carpetas/normas presentes en la base documental (LAU, Ley 12/2023, RDL 29/2026, Código Civil, LEC, LPH, IRPF alquileres, ITP/AJD compra, LCCI hipotecas, financiación/CIRBE y rentabilidad/estrategia de inversión).
    
    CONTENIDO (Muestra de todos los documentos):
    {sampled_context} 
    
    Responde ÚNICAMENTE con un JSON válido que sea una lista de strings.
    Ejemplo: ["Duración y prórrogas (persona física vs. jurídica)", "Actualización de renta e IRAV", "IRPF del alquiler: gastos, amortización 3% y reducciones", "ITP y valor de referencia en la compra", "Hipotecas (LCCI), DTI y riesgo CIRBE", "Rentabilidad neta, ROCE y estrategia de inversión"]
    """
    
    try:
        response = llamar_gemini_con_rotacion_y_reintento(
            model_name=model_name,
            contents=prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json")
        )
        topics = json.loads(response.text)
        if isinstance(topics, list) and len(topics) > 0:
            return topics
        return default_topics
    except Exception as e:
        print(f"Error generando temas dinámicos: {e}")
        return default_topics

def _get_gsheets_spreadsheet_url() -> Optional[str]:
    """Obtiene de forma segura la URL del Google Sheet desde st.secrets si está configurada."""
    try:
        return st.secrets["connections"]["gsheets"]["spreadsheet"]
    except Exception:
        return None


def log_user_prompt(
    prompt_text: str,
    worksheet_name: str,
    role: str = "User",
    response_text: str = "",
    session_id: str = "",
    doc_attached: Any = False,
    arquetipo: str = "",
    username: str = "",
    especialistas: str = "",
):
    """
    Registra un turno completo de conversación (session_id + timestamp + username + role + arquetipo + especialistas + prompt + response + doc_attached)
    en Google Sheets para trazabilidad y auditoría QA.
    Nunca registra el contenido de documentos adjuntados por el usuario (solo 'Sí (nombre)' o 'No').
    """
    if GSheetsConnection is None:
        print("GSheetsConnection no disponible. Saltando registro de conversación.")
        return

    if not prompt_text or not worksheet_name:
        return

    target_cols = ["session_id", "timestamp", "username", "role", "arquetipo", "especialistas", "prompt", "response", "doc_attached", "feedback_usuario"]

    if isinstance(doc_attached, str) and doc_attached.strip():
        doc_flag = f"Sí ({doc_attached.strip()})" if doc_attached.strip() not in ("Sí", "No") else doc_attached.strip()
    elif doc_attached:
        doc_flag = "Sí"
    else:
        doc_flag = "No"

    ts_now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        conn = st.connection("gsheets", type=GSheetsConnection)
        url = _get_gsheets_spreadsheet_url()
        
        new_prompt_df = pd.DataFrame([
            {
                "session_id": session_id or "sin_sesion",
                "timestamp": ts_now,
                "username": (username or "").strip() or "anonimo",
                "role": role,
                "arquetipo": arquetipo or "",
                "especialistas": especialistas or "",
                "prompt": prompt_text,
                "response": (response_text or "")[:15000],
                "doc_attached": doc_flag,
                "feedback_usuario": "",
            }
        ])

        try:
            existing_df = (
                conn.read(spreadsheet=url, worksheet=worksheet_name, ttl=0)
                if url else conn.read(worksheet=worksheet_name, ttl=0)
            )
            if existing_df is None or existing_df.empty:
                existing_df = pd.DataFrame(columns=target_cols)
            else:
                existing_df = existing_df.dropna(how="all")
                if "prompt" not in existing_df.columns:
                    existing_df = pd.DataFrame(columns=target_cols)
                else:
                    for col in target_cols:
                        if col not in existing_df.columns:
                            existing_df[col] = ""
                    existing_df = existing_df[target_cols]
        except Exception:
            existing_df = pd.DataFrame(columns=target_cols)

        updated_df = pd.concat([existing_df, new_prompt_df], ignore_index=True)
        if url:
            conn.update(spreadsheet=url, worksheet=worksheet_name, data=updated_df)
        else:
            conn.update(worksheet=worksheet_name, data=updated_df)
        return ts_now

    except Exception as e:
        # Fallo silencioso para no impactar la experiencia de usuario
        print(f"Error al registrar conversación en Google Sheets ({worksheet_name}): {e}")
        return ts_now


def update_prompt_feedback(
    worksheet_name: str,
    session_id: str,
    log_timestamp: str,
    feedback_value: str,
) -> bool:
    """Actualiza la columna `feedback_usuario` (👍/👎 + comentario) en Prompts_Inmobiliaria."""
    if GSheetsConnection is None or not worksheet_name or not feedback_value:
        return False
    try:
        conn = st.connection("gsheets", type=GSheetsConnection)
        url = _get_gsheets_spreadsheet_url()
        df = (
            conn.read(spreadsheet=url, worksheet=worksheet_name, ttl=0)
            if url else conn.read(worksheet=worksheet_name, ttl=0)
        )
        if df is None or df.empty:
            return False
        df = df.dropna(how="all").copy()
        if "feedback_usuario" not in df.columns:
            df["feedback_usuario"] = ""

        # Localizar fila exacta por session_id + timestamp (con fallback a la última de la sesión)
        mask = (
            df["session_id"].astype(str).str.strip() == str(session_id).strip()
        ) & (
            df["timestamp"].astype(str).str.strip() == str(log_timestamp).strip()
        )
        idxs = df.index[mask].tolist()
        if not idxs and session_id:
            mask_sid = df["session_id"].astype(str).str.strip() == str(session_id).strip()
            idxs = df.index[mask_sid].tolist()[-1:]
        if not idxs:
            return False

        df.loc[idxs[-1], "feedback_usuario"] = str(feedback_value).strip()[:300]
        if url:
            conn.update(spreadsheet=url, worksheet=worksheet_name, data=df)
        else:
            conn.update(worksheet=worksheet_name, data=df)
        return True
    except Exception as e:
        print(f"Error actualizando feedback_usuario en Google Sheets: {e}")
        return False


def get_logged_prompts(worksheet_name: str):
    """Recupera los prompts registrados desde Google Sheets."""
    if GSheetsConnection is None:
        return pd.DataFrame()

    try:
        conn = st.connection("gsheets", type=GSheetsConnection)
        url = _get_gsheets_spreadsheet_url()
        df = (
            conn.read(spreadsheet=url, worksheet=worksheet_name, ttl=0)
            if url else conn.read(worksheet=worksheet_name, ttl=0)
        )
        if df is None or df.empty:
            return pd.DataFrame()
        return df.dropna(how="all")
    except Exception as e:
        print(f"Error leyendo prompts ({worksheet_name}): {e}")
        return pd.DataFrame()

def calculate_roi_metrics(time_saved_per_interaction, cost_per_hour, participation_threshold=10):
    """Calcula las métricas de ROI basado en la fórmula de Olivia España."""
    data = {}
    try:
        if GSheetsConnection:
            conn = st.connection("gsheets", type=GSheetsConnection)
            df = conn.read(worksheet="Users", ttl=0)
            
            url = None
            try:
                url = st.secrets["connections"]["gsheets"]["spreadsheet"]
            except Exception:
                pass
            
            df = conn.read(spreadsheet=url, worksheet="Users", ttl=0) if url else conn.read(worksheet="Users", ttl=0)
            
            if not df.empty and "username" in df.columns:
                data = df.set_index("username").to_dict(orient="index")
    except Exception:
        pass

    if not data:
        return None

    # Excluir admin del cálculo para medir solo usuarios reales
    users = [u for k, u in data.items() if k != 'admin']
    N = len(users)
    
    if N == 0:
        return {"N": 0, "P": 0, "F": 0, "AH_op": 0, "Me": 1.0, "Total_Value": 0.0, "active_count": 0}

    # P: Tasa de participación (usuarios con >= 10 usos)
    # Usamos 'active_sessions' como métrica de uso
    active_users = [u for u in users if u.get("active_sessions", 0) >= participation_threshold]
    n_active = len(active_users)
    P = n_active / N
    
    # F: Frecuencia media (de los usuarios activos)
    if n_active > 0:
        avg_freq = sum(u.get("active_sessions", 0) for u in active_users) / n_active
    else:
        avg_freq = 0
        
    # AH_op = (N * P) * (F * Ts)
    AH_op = (N * P) * (avg_freq * time_saved_per_interaction)
    
    # Me: Multiplicador de Evolución
    # Promedio del multiplicador de los usuarios activos
    max_level_idx = len(BELTS) - 1
    if max_level_idx < 1: max_level_idx = 1
    
    sum_me = 0
    sum_me_hist = 0
    if n_active > 0:
        for u in active_users:
            score = u.get("score", 0)
            # Encontrar índice del cinturón (0 a 6)
            idx = 0
            for i, belt in enumerate(BELTS):
                if score >= belt["threshold"]:
                    idx = i
                else:
                    break
            
            # Fórmula: 1 + (Nivel Actual - 1) / Nivel Máximo
            # Dado que idx es base 0, equivale a (Nivel Actual - 1)
            me_user = 1 + (idx / max_level_idx)
            sum_me += me_user
            # Para el histórico, asumimos evolución lineal: Promedio entre inicio (1.0) y actual
            sum_me_hist += (1.0 + me_user) / 2
        Me = sum_me / n_active
        Me_avg = sum_me_hist / n_active
    else:
        Me = 1.0
        Me_avg = 1.0
        
    # Valor Total
    # Usamos Me_avg para el cálculo histórico porque los usuarios no empezaron siendo expertos
    total_value = (AH_op * Me_avg) * cost_per_hour
    
    return {
        "N": N,
        "P": P,
        "F": avg_freq,
        "AH_op": AH_op,
        "Me": Me,
        "Me_avg": Me_avg,
        "Total_Value": total_value,
        "active_count": n_active
    }

def calculate_historical_improvement_rate(current_me, avg_sessions, freq_monthly):
    """
    Calcula una tasa de mejora mensual sugerida basada en el histórico real.
    Estima cuánto ha mejorado el usuario promedio por mes de uso.
    """
    if freq_monthly <= 0 or avg_sessions <= 0:
        return 0.0
    
    # Estimar meses que llevan usando la herramienta (Sesiones Totales / Frecuencia Mensual)
    estimated_months = avg_sessions / freq_monthly
    if estimated_months < 1.0: estimated_months = 1.0
    
    # Mejora total obtenida hasta ahora (Me actual - Base 1.0)
    total_improvement = current_me - 1.0
    if total_improvement < 0: total_improvement = 0.0
    
    # Tasa mensual lineal
    return total_improvement / estimated_months

# --- MOTOR DE CÁLCULO ROI Y VISUALIZACIÓN ---

class CalculadoraROI:
    """
    Motor lógico para el cálculo de ROI en proyectos de gestión del cambio.
    Modela el impacto financiero basado en la adopción y la evolución del aprendizaje.
    """

    def __init__(
        self,
        n_usuarios: int,
        coste_hora: float,
        inversion_inicial: float,
        tiempo_ahorrado_mins: float,
        frecuencia_uso_mensual: float,
        tasa_adopcion_pct: float,
        nivel_promedio_inicial: float,
        tasa_mejora_mensual: float
    ) -> None:
        self.n_usuarios = n_usuarios
        self.coste_hora = coste_hora
        self.inversion_inicial = inversion_inicial
        self.tiempo_ahorrado_hours = tiempo_ahorrado_mins / 60.0
        self.frecuencia_uso_mensual = frecuencia_uso_mensual
        self.tasa_adopcion_pct = tasa_adopcion_pct
        self.nivel_promedio_inicial = nivel_promedio_inicial
        self.tasa_mejora_mensual = tasa_mejora_mensual

    def proyectar_ahorro_temporal(self, meses: int) -> List[Dict[str, Any]]:
        proyeccion = []
        ahorro_acumulado = 0.0

        # Cálculo del Ahorro Base (Constante operativa)
        usuarios_activos = self.n_usuarios * self.tasa_adopcion_pct
        ahorro_base_mensual = (
            usuarios_activos * 
            self.frecuencia_uso_mensual * 
            self.tiempo_ahorrado_hours * 
            self.coste_hora
        )

        for t in range(1, meses + 1):
            # 1. Calcular Multiplicador de Evolución (Me)
            factor_aprendizaje = 1 + (t * self.tasa_mejora_mensual)
            # Aplicamos el factor de aprendizaje a la eficiencia total (Base + Bonus Nivel)
            # Antes solo aplicaba al bonus, lo que anulaba el efecto en usuarios principiantes
            multiplicador_evolucion = (1 + (self.nivel_promedio_inicial / 10.0)) * factor_aprendizaje

            # 2. Calcular Ahorros
            ahorro_total_mensual = ahorro_base_mensual * multiplicador_evolucion
            ahorro_extra_evolucion = ahorro_total_mensual - ahorro_base_mensual
            
            # 3. Acumulados y ROI
            ahorro_acumulado += ahorro_total_mensual
            roi_perc = ((ahorro_acumulado - self.inversion_inicial) / self.inversion_inicial) * 100 if self.inversion_inicial > 0 else 0
            break_even_alcanzado = ahorro_acumulado >= self.inversion_inicial

            registro_mes = {
                "mes": t,
                "ahorro_base": round(ahorro_base_mensual, 2),
                "ahorro_extra_evolucion": round(ahorro_extra_evolucion, 2),
                "ahorro_total_mensual": round(ahorro_total_mensual, 2),
                "ahorro_acumulado": round(ahorro_acumulado, 2),
                "inversion_objetivo": self.inversion_inicial,
                "roi_perc": round(roi_perc, 2),
                "break_even_alcanzado": break_even_alcanzado
            }
            proyeccion.append(registro_mes)

        return proyeccion

def graficar_break_even(df: pd.DataFrame):
    if go is None:
        st.error("La librería 'plotly' no está instalada. Ejecuta: pip install plotly")
        return None
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=df['mes'], y=df['inversion_objetivo'], mode='lines', name='Inversión Inicial', line=dict(color='firebrick', width=2, dash='dash')))
    fig.add_trace(go.Scatter(x=df['mes'], y=df['ahorro_acumulado'], mode='lines+markers', name='Ahorro Acumulado', line=dict(color='mediumseagreen', width=3), fill='tozeroy', fillcolor='rgba(60, 179, 113, 0.1)'))
    fig.update_layout(title="<b>Punto de Equilibrio (Break Even)</b><br><sup>Cruce de Inversión vs Retorno Acumulado</sup>", xaxis_title="Meses", yaxis_title="Valor (€)", template="plotly_white", hovermode="x unified")
    return fig

def graficar_evolucion_roi(df: pd.DataFrame):
    if go is None:
        return None
    colors = ['crimson' if val < 0 else 'forestgreen' for val in df['roi_perc']]
    fig = go.Figure()
    fig.add_trace(go.Bar(x=df['mes'], y=df['roi_perc'], marker_color=colors, text=df['roi_perc'].apply(lambda x: f"{x}%"), textposition='auto'))
    fig.update_layout(title="<b>Evolución del ROI (%)</b><br><sup>Retorno sobre la Inversión mes a mes</sup>", xaxis_title="Meses", yaxis_title="ROI (%)", template="plotly_white", shapes=[dict(type="line", x0=0, x1=max(df['mes'])+0.5, y0=0, y1=0, line=dict(color="black", width=1))])
    return fig

def graficar_impacto_aprendizaje(df: pd.DataFrame):
    if go is None:
        return None
    fig = go.Figure()
    fig.add_trace(go.Bar(x=df['mes'], y=df['ahorro_base'], name='Ahorro Operativo Base', marker_color='steelblue'))
    fig.add_trace(go.Bar(x=df['mes'], y=df['ahorro_extra_evolucion'], name='Ahorro por Evolución (Me)', marker_color='darkorange'))
    fig.update_layout(title="<b>Impacto Económico de la Evolución</b><br><sup>Diferencia entre uso básico y experto</sup>", xaxis_title="Meses", yaxis_title="Ahorro Mensual (€)", barmode='stack', template="plotly_white", legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1))
    return fig

def analyze_prompt_patterns(prompts_list):
    """Analiza una lista de prompts para identificar patrones, temáticas e inquietudes."""
    client = init_gemini()
    if not client or not prompts_list:
        return []

    model_name = CLIENT_CONFIG.get("ai_model_fast", "gemini-2.5-flash")
    
    # Tomamos una muestra representativa si son muchos para no saturar el contexto
    sample_prompts = prompts_list[:50] if len(prompts_list) > 50 else prompts_list
    text_data = "\n".join([f"- {p}" for p in sample_prompts]) 

    prompt = f"""
    Analiza la siguiente lista de prompts.
    Formato de entrada: "[ROL] Texto del prompt".

    INSTRUCCIONES:
    1. FILTRADO ESTRICTO: Ignora saludos, despedidas, frases genéricas ("hola", "gracias"), respuestas cortas de tests (ej. "a", "b", "c", "si", "no"), monosílabos y textos sin sentido semántico o valor de análisis.
    2. JERARQUÍA: Identifica ROL -> TEMÁTICA -> INQUIETUD.
    3. AGRUPACIÓN:
       - Agrupa por ROL primero.
       - Dentro del rol, agrupa por TEMÁTICA.
       - Dentro de la temática, agrupa por INQUIETUD semántica (si preguntan lo mismo con otras palabras).
       - Si dos roles preguntan lo mismo, deben aparecer como entradas separadas (una para cada rol).
    
    LISTA:
    {text_data}
    
    SALIDA JSON (Lista de objetos):
    [
        {{
            "rol": "Manager",
            "tematica": "Gestión de Stakeholders",
            "inquietud": "Mapa de Empatía",
            "frecuencia": 2,
            "ejemplos": ["prompt 1", "prompt 2"]
        }}
    ]
    """

    try:
        response = llamar_gemini_con_rotacion_y_reintento(
            model_name=model_name,
            contents=prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json")
        )
        return json.loads(response.text)
    except Exception as e:
        print(f"Error analizando patrones: {e}")
        return []

def graficar_patrones_prompts(data):
    """Genera un Treemap jerárquico: Rol -> Temática -> Inquietud."""
    if go is None or not data:
        return None
    
    ids = []
    labels = []
    parents = []
    values = []
    hover_text = []
    customdata = []
    
    # Nodo Raíz
    root_id = "ROOT"
    ids.append(root_id)
    labels.append("Temáticas")
    parents.append("")
    values.append(0) # Se calculará automáticamente o se ignora en visualización
    hover_text.append("Total")
    customdata.append("Global (Visión General)")

    # Estructuras auxiliares para evitar duplicados de nodos padres
    roles_added = set()
    topics_added = set()

    for item in data:
        rol = item.get('rol', 'General')
        tematica = item.get('tematica', 'Varios')
        # Asegurar que tematica no sea nula
        if not tematica: tematica = "Varios"
        
        # 1. Nivel ROL
        role_id = f"ROLE_{rol}"
        if role_id not in roles_added:
            ids.append(role_id)
            labels.append(rol)
            parents.append(root_id)
            values.append(0)
            hover_text.append(f"Rol: {rol}")
            roles_added.add(role_id)
            customdata.append(f"Rol: {rol}")
            
        # 2. Nivel TEMÁTICA (Única por Rol)
        topic_id = f"TOPIC_{rol}_{tematica}"
        if topic_id not in topics_added:
            ids.append(topic_id)
            labels.append(tematica)
            parents.append(role_id)
            values.append(0)
            hover_text.append(f"Temática: {tematica}")
            topics_added.add(topic_id)
            customdata.append(f"Tema: {tematica}")

    # 3. Nivel INQUIETUD (Hojas)
    for i, item in enumerate(data):
        rol = item.get('rol', 'General')
        tematica = item.get('tematica', 'Varios')
        if not tematica: tematica = "Varios"
        inquietud = item.get('inquietud', 'Consulta')
        freq = item.get('frecuencia', 1)
        ejemplos = "<br>".join([f"- {ex}" for ex in item.get('ejemplos', [])[:3]])
        
        topic_id = f"TOPIC_{rol}_{tematica}"
        leaf_id = f"LEAF_{i}" # ID único simple
        
        ids.append(leaf_id)
        labels.append(f"{inquietud} ({freq})")
        parents.append(topic_id)
        values.append(freq)
        hover_text.append(f"<b>{inquietud}</b><br>Frecuencia: {freq}<br>Ejemplos:<br>{ejemplos}")
        customdata.append(f"Inquietud: {inquietud}")

    fig = go.Figure(go.Treemap(
        ids=ids,
        labels=labels,
        parents=parents,
        values=values,
        textinfo="label",
        hovertext=hover_text,
        hoverinfo="text",
        marker=dict(colorscale='Teal'),
        customdata=customdata
    ))
    
    fig.update_layout(
        title="<b>Mapa de Inquietudes (Jerarquía: Rol > Temática > Inquietud)</b>",
        margin=dict(t=50, l=0, r=0, b=0)
    )
    return fig

def generate_action_plan(patterns, focus="Global", knowledge_context=""):
    """Genera un plan de acción estratégico basado en los patrones de inquietudes."""
    client = init_gemini()
    if not client:
        return "⚠️ Error: No se pudo conectar con el motor de IA para generar el plan."

    model_name = CLIENT_CONFIG.get("ai_model_fast", "gemini-2.5-flash")
    
    # Serializar patrones (limitado para no saturar contexto si hay muchos)
    patterns_summary = json.dumps(patterns[:30], indent=2, ensure_ascii=False)
    
    prompt = f"""
    Actúa como un Consultor Estratégico de Formación y Desarrollo (L&D).
    Analiza los siguientes patrones de consultas de usuarios (inquietudes detectadas en la plataforma):
    
    CONTEXTO DE LA BASE DE CONOCIMIENTO (Referencia):
    {knowledge_context[:10000] if knowledge_context else "No disponible."}
    
    DATOS DE TENDENCIAS:
    {patterns_summary}
    
    TU TAREA:
    Diseñar un PLAN DE ACCIÓN recomendado para mejorar la capacitación.
    
    ENFOQUE DEL ANÁLISIS: {focus}
    
    INSTRUCCIONES:
    1. PRIORIZACIÓN POR PESO: Observa la 'frecuencia' de cada inquietud. Tu plan DEBE priorizar y dar más peso a los temas con mayor frecuencia (mayor número de interacciones).
    2. Si el enfoque es 'Global', identifica las brechas de conocimiento más críticas en toda la organización.
    3. Si el enfoque es un 'Rol' o 'Tema' específico, propón soluciones tácticas para ese segmento.
    4. FORMATO: Usa Markdown. Estructura: "Diagnóstico (Priorizado por Peso)", "Acciones Inmediatas (Quick Wins)" y "Propuesta de Contenido a Largo Plazo".
    5. Sé ejecutivo, directo y orientado a resultados.
    """
    
    try:
        response = llamar_gemini_con_rotacion_y_reintento(
            model_name=model_name,
            contents=prompt
        )
        return response.text
    except Exception as e:
        return f"Error generando el plan de acción: {e}"