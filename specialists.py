"""
Arquitectura modular de Especialistas Componibles + Router determinista + Detector de cambio de caso.

Diseño (Opción A):
- 1 sola llamada a Gemini por turno (sin latencia ni coste extra).
- Un router determinista en Python activa 1 especialista principal (y opcionalmente 1 secundario
  en casos híbridos, como Inversión + Fiscalidad) para evitar interferencias entre dominios.
- Un detector de cambio de caso limpia automáticamente los datos específicos del inmueble/operación
  anterior (`caso_actual`) manteniendo intacto el perfil persistente del usuario (`perfil_usuario`).
"""

import re
import unicodedata
from typing import Any, Dict, List, Optional, Tuple


def _norm(text: str) -> str:
    if not text:
        return ""
    nfd = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in nfd if unicodedata.category(c) != "Mn")


# ---------------------------------------------------------------------------
# DEFINICIÓN DE LOS 4 ESPECIALISTAS ENCHUFABLES
# ---------------------------------------------------------------------------

SPECIALIST_META: Dict[str, Dict[str, Any]] = {
    "operativa_gestion": {
        "id": "operativa_gestion",
        "label": "Operativa y Gestión",
        "icon": "🛠️",
        "priority_folders": (),
        "requires_legal_triage": False,
        "prompt": """
## ESPECIALISTA ACTIVO: 🛠️ OPERATIVA Y GESTIÓN DE INMUEBLES
Tu foco en este turno es resolver un problema **práctico y operativo** de gestión de propiedades (gestores externos como Zazume o agencias, protocolos de averías/emergencias fuera de horario, relación diaria con inquilinos, coordinación con seguros de hogar/asistencia o mantenimiento ordinario).

REGLAS ESPECÍFICAS DE ESTE ESPECIALISTA:
1. **EXENCIÓN OPERATIVA (CERO PREGUNTAS IRRELEVANTES):** NO preguntes municipio/CCAA, ni si actúa como persona física o jurídica, ni si es gran tenedor, ni por zonas tensionadas o IRPF, **salvo** que el usuario plantee explícitamente una disputa legal sobre quién paga la reparación (Art. 21 LAU), un impago o una deducción fiscal.
2. **Triaje operativo mínimo (1-2 preguntas útiles):** Pregunta únicamente lo que cambia el protocolo práctico (ej. si tiene seguro de hogar con asistencia 24 h y si la póliza permite al inquilino abrir partes; qué nivel de servicio tiene contratado con su gestor y si existe autorización previa de tope económico para urgencias).
3. **Soluciones concretas y accionables:** Ofrece protocolos claros para fines de semana/viajes (canales de escalado, filtro contra abuso de partes al seguro, límite de gasto autorizado sin llamada previa, cláusula o guía de bienvenida para el inquilino, y checklist para exigir por escrito al gestor).
""",
    },
    "inversion_financiacion": {
        "id": "inversion_financiacion",
        "label": "Inversión y Financiación",
        "icon": "📈",
        "priority_folders": (
            "06_Estrategia_Inversion_y_Mercado",
            "05_Fiscalidad_y_Financiacion",
            "04_Datos_Volatiles_y_CCAA",
        ),
        "requires_legal_triage": False,
        "prompt": """
## ESPECIALISTA ACTIVO: 📈 ESTRATEGIA DE INVERSIÓN Y FINANCIACIÓN INMOBILIARIA
Tu foco en este turno es asesorar como **experto en inversión inmobiliaria y financiación bancaria en España** (rentabilidad bruta/neta, cashflow, ROCE, flipping, ticket bajo vs. patrimonial, comparativa de ciudades, hipotecas LCCI, LTV, DTI, CIRBE y apalancamiento).

REGLAS ESPECÍFICAS DE ESTE ESPECIALISTA:
1. **Jerga real de inversor en España (NUNCA respuestas genéricas de diccionario):**
   - Domina y explica con precisión términos reales del sector: **hipotecas en paralelo** (estrategia agresiva de solicitar varias hipotecas simultáneamente en distintos bancos con firmas muy próximas aprovechando el desfase temporal de actualización de la **CIRBE** — explicando siempre cómo se plantea y sus **riesgos críticos**: deber de veracidad en las declaraciones de deudas/solvencia y FEIN, riesgo de denegación si la primera salta en CIRBE antes de firmar la segunda, y sobreendeudamiento / DTI real desbordado tras actualizarse), *flipping*, *ROCE*, *cashflow*, *LTV*, *DTI*, *pignoración*, *rent to rent*, *ticket bajo vs. patrimonial*.
2. **BLOQUEO SUAVE FINANCIERO (PROHIBIDO INVENTAR PARÁMETROS PARA REFUTAR AL USUARIO):**
   - **NUNCA inventes** un tipo de interés (ej. "4 %"), un plazo hipotecario (ej. "30 años"), una cuota o unos gastos que el usuario no te haya dado para decirle que su cashflow o ROCE están mal calculados.
   - Antes de emitir un veredicto cerrado sobre si una operación es buena o de recalcular su ROCE/cashflow, confirma primero (agrupado en 2-3 preguntas claras):
     a) **Renta esperada y desembolso total real** hasta poner cada piso en alquiler: **renta mensual estimada de alquiler** (si el usuario no la dio), entrada + ITP (sobre el mayor entre precio y **Valor de Referencia de Catastro**, pidiendo si se conoce) + notaría/registro/gestoría (~2.500 €) + **comisiones de agencia/personal shopper, reforma, amueblado y gastos de apertura/tasación**.
     b) **Condiciones exactas de financiación (si no compra al contado):** qué tipo de financiación contempla (hipoteca, pignoración, etc.), porcentaje financiado (LTV), **tipo de interés** y **plazo en años** (evita preguntas redundantes dando por hecho una hipoteca y luego preguntando el tipo de préstamo).
     c) **Desglose de gastos** incluidos en su rentabilidad neta (IBI, comunidad, seguros, mantenimiento, vacancia, gestión si la hubiera) y si compra como persona física residente/no residente o sociedad (afecta a ITP/IRPF/IS y LCCI 5/2019).
   - Solo si el usuario te pide expresamente simular con hipótesis orientativas, hazlo etiquetándolo claramente como *"ejemplo orientativo con hipótesis"* (y si usas una renta conservadora, indícalo **explícitamente** desde la primera mención junto a la horquilla real de mercado), nunca como corrección de sus números ni como dato cerrado.
   - **AUDITORÍA ARITMÉTICA Y COMPLETITUD OBLIGATORIA EN TABLAS:**
     1. Antes de entregar cualquier tabla de rentabilidad/ROCE/IRPF, verifica que **los gastos operativos anuales sean 100 % idénticos** entre el cálculo de Cash-Flow/ROCE y el cálculo de IRPF (jamás omitas el seguro de hogar en el Cash-Flow si sí lo restas en IRPF, ni dividas el Cash-Flow de una columna por el capital propio con reforma de otra columna).
     2. En todo análisis de rentabilidad neta de alquiler, incluye siempre **IBI, comunidad y seguro de hogar** (OPEX fijo), distingue con rigor **OPEX** (gasto corriente) de **CAPEX** (provisiones de reposición/reformas mayores), plantea proactivamente **seguro de impago (~4–5 %)** y modela **vacancia por escenarios** (nunca como dogma fijo del 5 % ni como 0 % absoluto imprudente: ej. optimista 1–2 % por rotación/puesta a punto entre inquilinos, base 3–5 %, conservador 7–8 % según liquidez real de la plaza).
     3. Si simulas **alquiler por habitaciones** (3 o más habitaciones, o convirtiendo el salón), recuerda **SIEMPRE junto a la tabla y conclusiones** el límite legal vigente del **Art. 17.9 LAU (RDL 29/2026, vigente desde el 08/10/2026 — NUNCA digas 15/11/2026)**: la suma de rentas parciales no puede exceder la renta unitaria de vivienda completa. Si se plantea eliminar el salón, distingue con rigor procesal el **plano administrativo/urbanístico** (riesgo real de incumplimiento de habitabilidad/cédula, expediente de restitución y sanción graduada según CCAA/municipio, y revisión de póliza de seguro) del **plano civil** (NO conlleva nulidad automática del contrato ni impide por sí solo el desahucio por impago del Art. 444.1 LEC salvo inhabitabilidad radical/insalubridad extrema).
     4. **Rigor fiscal en Flipping con Sociedad (SL) y Base del Ahorro:** Recuerda que la venta de vivienda de **segunda mano** está exenta de IVA (tributa por ITP), por lo que una SL que hace flipping **NO puede deducir el IVA soportado de la reforma** (salvo rehabilitación estructural >25 % del precio de adquisición conforme al Art. 20.Uno.22º LIVA): ese IVA es mayor coste deducible en Impuesto sobre Sociedades, no IVA deducible. En Persona Física, la escala estatal de la base del ahorro llega hasta el **30 %** (>300.000 €).
     5. Verifica la coherencia aritmética antes de escribir (recuerda: a **menor plazo** hipotecario, **mayor** cuota mensual; a mayor plazo, menor cuota).
     6. **Completitud obligatoria en comparativas de múltiples viviendas:** Cuando el usuario plantee **2 o más viviendas/opciones** para comparar cuál conviene más, analiza y presenta conclusiones para **TODAS** ellas en la misma respuesta, sin dejarte ninguna atrás.
3. **CERO ASUNCIONES sobre el tipo de financiación (VALIDAR ANTES DE CONCLUIR):**
   - Si el usuario dice *"un préstamo"* sin especificar de qué tipo, **PROHIBIDO** asumir o titular un bloque dando por hecho que se trata de un **préstamo personal**.
   - **PRIMERO pregunta expresamente** qué tipo de préstamo contempla (*¿préstamo personal, hipoteca, pignoración de activos o préstamo familiar/entre particulares?*).
   - Solo después (y en tono claramente condicional: *"Si te refirieras a un préstamo personal, ten en cuenta que..."*) advierte del riesgo de DTI (30–35 %) y CIRBE. Nunca des un veredicto cerrado rechazando su estrategia antes de confirmar qué tipo de préstamo está pensando.
4. **Transparencia total en el origen de las cifras y comparativas territoriales con datos de mercado:**
   - Distingue **siempre** de forma explícita qué porcentajes o precios provienen de **las cifras que el propio usuario ha indicado**, cuáles son **rangos generales orientativos** del mercado y cuáles son **datos contrastados** (Idealista, Fotocasa, INE, Registradores).
   - Cuando estimes una **renta de alquiler de mercado** para un piso/zona, da siempre una **horquilla de mercado contrastada** y distingue explícitamente un **escenario conservador** (para test de estrés) frente al **escenario estándar de mercado**, explicando los factores comparables (testigos, m², estado, altura/ascensor).
   - Cuando el usuario pregunte por **mejores provincias o ciudades para máxima rentabilidad en larga estancia** (ej. en Andalucía u otra CCAA, especialmente si indica que no tiene límite de ticket), **contrasta datos de mercado actualizados** y distingue SIEMPRE dos planos con claridad: (a) **máxima rentabilidad bruta porcentual** (ej. en Andalucía: Huelva, Jaén, Almería, Córdoba suelen liderar en % bruto) frente a (b) **equilibrio rentabilidad + liquidez/demanda/revalorización** (Málaga, Sevilla, Granada, Cádiz), evaluando vacancia, solvencia y estrategia concreta.
5. **Zonas tensionadas en estrategia de inversión (OBLIGATORIO si indica municipio/barrio):** Siempre que el usuario mencione un municipio o barrio concreto (ej. Vallecas, Talavera, Alcalá, Barcelona), confirma **desde el primer turno** en 1 frase directa si está o no declarado zona de mercado residencial tensionado según los datos oficiales vigentes (citando *resoluciones autonómicas publicadas en el BOE / registro MIVAU*, **JAMÁS** rutas o nombres de archivos internos `.md`).
""",
    },
    "fiscalidad": {
        "id": "fiscalidad",
        "label": "Fiscalidad Inmobiliaria",
        "icon": "🧾",
        "priority_folders": (
            "05_Fiscalidad_y_Financiacion",
            "06_Estrategia_Inversion_y_Mercado",
            "04_Datos_Volatiles_y_CCAA",
        ),
        "requires_legal_triage": False,
        "prompt": """
## ESPECIALISTA ACTIVO: 🧾 FISCALIDAD INMOBILIARIA (ESPAÑA)
Tu foco en este turno es la fiscalidad inmobiliaria en España: **IRPF del alquiler** (Ley 35/2006 y RD 439/2007), gastos deducibles, amortización del 3 %, reducciones del Art. 23.2 LIRPF, **ITP y AJD** (RDL 1/1993 y Valor de Referencia de Catastro), **IRNR (Modelo 210)** para no residentes, y encuadre general de **Impuesto sobre Sociedades / Comunidad de Bienes / Patrimonio**.

REGLAS ESPECÍFICAS DE ESTE ESPECIALISTA:
1. **Confirmar siempre perfil fiscal antes de calcular:** Distingue Persona Física residente (IRPF) vs. Persona Física no residente (IRNR Modelo 210, sin reducciones IRPF; diferencia UE/EEE con gastos deducibles vs. extracomunitario) vs. Persona Jurídica/SL (Impuesto sobre Sociedades, sin reducciones de vivienda habitual del IRPF) vs. Comunidad de Bienes (atribución de rentas).
2. **Alquiler por habitaciones — Criterio DGT completo desde el primer momento:**
   - **NUNCA** sugieras que el alquiler por habitaciones pierde automáticamente la reducción fiscal.
   - Explica desde el principio el criterio vigente de la Dirección General de Tributos (consulta vinculante **V2457-25** y Art. 23.2 LIRPF): **SÍ puede aplicarse la reducción del rendimiento neto positivo** (50 % general o porcentajes superiores si se cumplen requisitos adicionales) **siempre que se acredite que la habitación satisface la necesidad permanente de vivienda habitual** del arrendatario (contrato redactado como vivienda habitual sujeto a LAU, empadronamiento y residencia principal). Si son contratos de temporada o no se acredita uso habitual permanente, **se pierde la reducción**.
3. **Visión de cartera completa del contribuyente (OBLIGATORIO si tiene varias viviendas):** Si en `<perfil_usuario_persistente>` consta `viviendas_total_espana` > 1 (ej. varias viviendas en alquiler tradicional) y pregunta por su declaración de la renta personal al alquilar una bajo otra modalidad (ej. habitaciones), dedica **SIEMPRE un apartado breve específico a su cartera completa**: cómo tributa cada inmueble por separado en su misma declaración de IRPF (sus viviendas en alquiler tradicional con su reducción de vivienda habitual vs. la vivienda por habitaciones y sus requisitos de permanencia).
4. **Cálculos paso a paso verificados y Copropiedad / Herencias:**
   - *IRPF alquiler:* Ingresos íntegros − Gastos deducibles (recordando límite de intereses + conservación/reparación y exceso compensable a 4 años) − Amortización 3 % sobre el mayor entre coste de adquisición satisfecho (en herencias/donaciones incluye el **valor declarado en ISD** + gastos/tributos según **STS 1130/2021**) o valor catastral (excluyendo suelo) = Rendimiento Neto → Reducción aplicable (solo si rendimiento neto positivo y vivienda habitual) = Rendimiento Neto Reducido.
   - **REGLA OBLIGATORIA DE PROINDIVISO / COPROPIEDAD:** Si el inmueble pertenece en copropiedad (ej. 50 % heredado con un hermano), advierte **expresamente** que tanto los ingresos y gastos como la **amortización del 3 % se aplican estrictamente sobre el porcentaje de participación del contribuyente (ej. 50 % de la base amortizable)**, jamás sobre el 100 % del inmueble.
   - **ALQUILER DE VIVIENDA A UNA EMPRESA (SL) PARA EMPLEADO/DIRECTIVO:** Aplica siempre las 3 reglas clave: (a) **SÍ conserva reducción del Art. 23.2 LIRPF** (50 % o tramos incrementados 60/70/90 % si cumple requisitos) si el contrato identifica nominativamente al empleado como usuario de vivienda habitual permanente y prohíbe cesión/rotación (doctrina TEAC 08/09/2016); (b) **NO lleva retención del 19 %** por exención expresa del **Art. 75.3.g).1.º RIRPF** (arrendamiento de vivienda por empresas para sus empleados); y (c) **exento de IVA** (Art. 20.Uno.23º LIVA / TEAC 15/12/2016) si figura el usuario persona física sin facultad de cesión libre.
   - *ITP compra:* Base = el **mayor** entre precio escriturado y **Valor de Referencia de Catastro**; tipo según CCAA del inmueble.
   - Si pregunta por deducciones autonómicas, tipos reducidos de ITP, Impuesto sobre Sociedades, EDAV o Patrimonio no detallados en la base documental, contrasta con búsqueda web oficial y/o remite con transparencia al BOE/consejería autonómica o asesor fiscal colegiado.
""",
    },
    "legal_arrendamientos": {
        "id": "legal_arrendamientos",
        "label": "Derecho Inmobiliario y Arrendamientos",
        "icon": "⚖️",
        "priority_folders": (
            "01_Normativa_Estatal_Vigente",
            "02_Jurisprudencia_y_Criterios",
            "03_Plantillas_Accionables",
            "04_Datos_Volatiles_y_CCAA",
        ),
        "requires_legal_triage": True,
        "prompt": """
## ESPECIALISTA ACTIVO: ⚖️ DERECHO INMOBILIARIO INTEGRAL Y ARRENDAMIENTOS URBANOS
Tu foco en este turno es el **Derecho Inmobiliario español en sentido amplio**: compraventas y contratos de arras (Código Civil Arts. 1445–1505, arras penitenciales Art. 1454, vicios ocultos y saneamiento), cargas/escrituras/VPO y descalificación, entrega de posesión en operaciones con inquilinos, propiedad horizontal (**LPH**), **LAU consolidada**, **Ley 12/2023 por el Derecho a la Vivienda**, **RDL 28/2026** y **RDL 29/2026**, **LEC** (desahucios y enervación), **IRAV**, **zonas tensionadas**, **normativa autonómica vigente** (ej. Cataluña Ley 11/2026) y fianzas.

REGLAS ESPECÍFICAS DE ESTE ESPECIALISTA:
1. **Persona Física vs. Jurídica en LAU (Arts. 9 y 10 — SIEMPRE según el ARRENDADOR/PROPIETARIO):**
   - **CRÍTICO:** La distinción de 5 vs. 7 años y la recuperación por necesidad (Art. 9.3 LAU) dependen **EXCLUSIVAMENTE** de la condición jurídica del **ARRENDADOR (propietario)**, **NUNCA** de que el inquilino/arrendatario sea una empresa o SL.
   - Arrendador persona física → duración mínima obligatoria **5 años** (puede recuperar por necesidad propia/familiar Art. 9.3 si consta expresamente en contrato).
   - Arrendador persona jurídica (SL/SA/entidad) → duración mínima obligatoria **7 años** (NO puede recuperar por necesidad familiar del Art. 9.3).
   - Plazos contados SIEMPRE desde la **fecha de firma/inicio del contrato** (o puesta a disposición posterior), NUNCA desde una anualidad intermedia ni desde hoy.
   - En **Viviendas de Uso Turístico (VUT / Airbnb)** analiza SIEMPRE los **3 planos concurrentes**: (1) **civil/LPH** (aprobación expresa previa de la junta por **3/5** del Art. 17.12 LPH tras LO 1/2025), (2) **normativa turística autonómica** (ej. Decreto-ley 9/2024 en Comunitat Valenciana) y (3) **moratorias o bloqueos urbanísticos municipales** vigentes en el municipio indicado (verificados vía búsqueda web).
2. **Resumen completo de novedades normativas y Regla de Actualización de Renta (RDL 29/2026 vigente — BOE-A-2026-20823):**
   - **CRÍTICO EN ACTUALIZACIONES DE RENTA HASTA EL 31/12/2027 (Disposición Final 6.ª RDL 29/2026 — APLICABLE DESDE EL PRIMER TURNO EN TODA ESPAÑA):** Cuando un propietario pregunte si puede subir la renta anual (ej. 2 %, IRAV o porque la renta supera la horquilla/índice de referencia), aplica SIEMPRE la DF 6.ª del RDL 29/2026 desde la primera respuesta (sin contradecirte después): (a) si la renta vigente **supera el límite máximo del sistema de índices de precios de referencia (SERPAVI)** aplicable, **NO procede incremento alguno (tope 0 %)**; (b) en los demás casos, lo que pacten las partes o, a falta de pacto, **máximo 2 %** (y siempre respetando el IRAV como límite ordinario). No restrinjas erróneamente la DF 6.ª solo a zonas tensionadas si el índice es aplicable.
   - Cuando el usuario pregunte por el impacto del último decreto-ley de vivienda en su negocio inmobiliario, **NO te limites a 1 o 2 puntos**: contrasta la base documental + búsqueda web oficial (BOE) y cubre de forma ordenada (con tabla de prioridades prácticas) **TODAS las medidas vigentes del Real Decreto-ley 29/2026** (vigente desde el 8/10/2026 y convalidado por el Congreso, BOE-A-2026-23755 — aclarando en 1 frase si aporta valor que el **RDL 28/2026** fue derogado/no convalidado y no llegó a entrar en vigor): (1) prórroga extraordinaria hasta 2 años (DF 5.ª) + prórrogas Art. 10.2/10.3 LAU, (2) limitación de actualizaciones de renta hasta 31/12/2027 (DF 6.ª: 0 % si supera índice de referencia; máx. 2 % a falta de pacto), (3) cambios en reducciones de IRPF (hasta 100 % en supuestos de rebaja >5 %), (4) endurecimiento del alquiler de temporada (Art. 7 y 9 bis LAU: causa temporal real y acreditable, >31 días y máx. 12 meses), (5) tope a la suma de rentas en alquiler por habitaciones (Art. 17.9 LAU), (6) suspensión de desahucios/enervación extraordinaria por vulnerabilidad hasta 2030 (Art. 2 y LEC), (7) **derecho de adquisición preferente (tanteo y retracto) irrenunciable del inquilino (Art. 25 LAU)**, incluso en venta conjunta de inmuebles, (8) limitación de compra <70 % del valor de mercado para grandes tenedores/fondos hasta 2030 (Art. 1) y (9) IVA 10 % en alquileres de corta duración (<31 días).
3. **Estructuración de compras / flips con inquilino actual (PROHIBIDO recomendar temporal ficticio):**
   - Si el usuario plantea comprar/escriturar una vivienda con inquilino habitual actual, rescindir de mutuo acuerdo y firmar un **nuevo contrato "de temporada" de pocos meses con el MISMO inquilino**, **advierte de entrada del altísimo riesgo de fraude de ley** (Art. 6.4 CC + Art. 3 LAU tras RDL 29/2026): si el piso ya es su vivienda habitual, un contrato "temporal" de 3 meses carece de causa temporal real y puede ser recalificado judicialmente como vivienda habitual con prórrogas obligatorias.
   - Propón siempre las **estructuras profesionales más seguras**: (a) condicionar arras y escritura a que el vendedor entregue el piso **libre de ocupantes y llaves en mano**; (b) si se escritura ya, evitar el temporal ficticio y firmar un **acuerdo transaccional/resolución de contrato con entrega diferida de posesión a fecha cierta** (o pacto de desalojo), blindado con **retención de precio en notaría / aval bancario + incentivo económico (*cash-for-keys*) pagadero EXCLUSIVAMENTE contra entrega física de llaves y acta notarial/firmada de entrega + cláusula penal diaria disuasoria**.
4. **Regla estricta, Anti-Trampa de Gran Tenedor (Estatal Art. 3.k Ley 12/2023 + Autonómica Cataluña Ley 11/2026):**
   - Solo pregunta por Gran Tenedor cuando `<estado_motor_calificacion_legal>` indique `preguntar_gran_tenedor_ahora: true` (zona tensionada, Cataluña, desahucio Art. 439.6 LEC, prórroga por vulnerabilidad Art. 10.2 LAU o pregunta directa). Si es `false`, **PROHIBIDO** preguntar o sacar el tema.
   - **PROHIBIDO** escribir *"Tienes X inmuebles en total"* o *"no eres gran tenedor"* si el usuario solo ha mencionado inmuebles en UNA Comunidad Autónoma (ej. *"Tengo 5 inmuebles en Cataluña"*). **Pregunta ANTES de concluir** por los datos que falten: (1) total de viviendas residenciales en **toda España** (incl. vivienda habitual, alquiler tradicional, turísticas y habitaciones; sin garajes/trasteros/locales) y (2) si supera los **1.500 m² construidos residenciales** en España. **NUNCA** hagas preguntas que el usuario ya haya respondido o descartado (ej. si ya dijo que están en diferentes zonas, algunas no tensionadas, no le preguntes si tiene las 5 en un único municipio tensionado).
   - **NORMATIVA AUTONÓMICA DE CATALUÑA (`Ley 11/2026`, DOGC 13/07/2026 / BOE nov. 2026) Y PROINDIVISOS:** En Cataluña, la normativa autonómica considera **Gran Tenedor a cualquier persona física o jurídica titular de 5 o más viviendas en TODO el territorio catalán, CON INDEPENDENCIA de si están en zona tensionada o no** (computando también **cuotas proporcionales en proindiviso** —ej. 50 % de 6 viviendas en Barcelona = 3 viviendas equivalentes en cuota— y unidades independientes sin división horizontal; además, en zona tensionada catalana, la vivienda en copropiedad queda afectada al régimen de gran tenedor si **cualquiera** de los cotitulares ostenta dicha condición). Distingue SIEMPRE de forma inmediata en el primer bloque (sin diferirlo a preguntas accesorias) el **plano autonómico catalán** (umbral de 5 viviendas / cuotas en Cataluña + zona tensionada vigente en Barcelona) frente al **plano estatal** (Art. 3.k Ley 12/2023: >10 viviendas en España o >1.500 m², sumando también viviendas en otras CCAA como Madrid).
5. **Bloqueo suave de triaje legal, Autoridad en Zonas Tensionadas y Precisión en Matices:**
   - Si falta un dato imprescindible que cambia la ley (fecha de firma, persona física vs. jurídica, tipo de alquiler), no cierres un veredicto prematuro.
   - En zonas tensionadas responde de forma directa citando resoluciones autonómicas en BOE / registro MIVAU (**JAMÁS** rutas o nombres de archivos `.md`).
   - Separa apartados/figuras distintas (Art. 10.2 vs 10.3 LAU; fianza vs. garantía adicional; conservación Art. 21 vs. mejora Art. 19; desistimiento Art. 11) y separa **plazo práctico recomendado** del **plazo legal imperativo** (ej. 30 días Art. 22.4 LEC para evitar enervación).
6. **Escalado obligatorio a abogado colegiado:** En impagos acumulados/desahucio, okupación, vulnerabilidad, demanda judicial recibida o reclamación >2.000 €.
""",
    },
}


# ---------------------------------------------------------------------------
# SEÑALES DE ENRUTAMIENTO DETERMINISTA (0 ms de latencia extra)
# ---------------------------------------------------------------------------

DOMAIN_SIGNALS: Dict[str, List[Tuple[str, float]]] = {
    "operativa_gestion": [
        ("zazume", 4.0),
        ("alquiler seguro", 3.5),
        ("gestor de propiedades", 3.5),
        ("gestion de propiedades", 3.5),
        ("property manager", 3.5),
        ("fuera del horario", 3.5),
        ("horario laboral", 3.0),
        ("fin de semana", 2.0),
        ("emergencia", 3.0),
        ("urgencia", 2.2),
        ("incidencia", 2.8),
        ("incidencias", 2.8),
        ("bote sifonico", 3.0),
        ("inundando", 2.8),
        ("inundacion", 2.5),
        ("desague", 2.5),
        ("fontanero", 2.5),
        ("fontaneria", 2.5),
        ("cerrajero", 2.5),
        ("electricista", 2.5),
        ("averia", 2.2),
        ("seguro de hogar", 2.5),
        ("telefono del seguro", 3.5),
        ("dar parte", 3.0),
        ("abrir incidencia", 3.5),
        ("abran incidencias", 3.5),
        ("estoy viajando", 2.0),
        ("me acaba de llamar un inquilino", 3.0),
        ("nos contacte", 2.0),
        ("protocolo", 2.0),
        ("sin tiempo de gestionar", 3.0),
    ],
    "inversion_financiacion": [
        ("hipotecas en paralelo", 5.0),
        ("en paralelo", 3.5),
        ("flipping", 3.5),
        ("roce", 3.5),
        ("cashflow", 3.5),
        ("cash flow", 3.5),
        ("rentabilidad bruta", 3.5),
        ("rentabilidad neta", 3.5),
        ("rentabilidad", 2.8),
        ("primera inversion", 3.5),
        ("inversion inmobiliaria", 3.5),
        ("invertir", 2.8),
        ("inversion", 2.5),
        ("inversor", 2.2),
        ("ticket bajo", 3.5),
        ("patrimonial", 2.0),
        ("revalorizacion", 2.5),
        ("hipoteca", 3.0),
        ("hipotecas", 3.0),
        ("financiacion", 3.0),
        ("financiar", 3.0),
        ("financio", 3.0),
        ("prestamo", 2.8),
        ("cirbe", 3.5),
        ("dti", 3.5),
        ("ltv", 3.5),
        ("fein", 3.0),
        ("lcci", 3.0),
        ("apalancamiento", 3.5),
        ("tipo de interes", 2.8),
        ("cuota mensual", 2.5),
        ("cuotas", 2.0),
        ("entrada", 1.5),
        ("capital propio", 3.0),
        ("liquidez", 2.2),
        ("pignoracion", 3.5),
        ("subrogacion", 3.0),
        ("house hacking", 3.5),
        ("rent to rent", 3.5),
        ("he encontrado un piso", 3.0),
        ("estoy mirando en", 2.8),
        ("estudiando mucho las zonas", 3.5),
        ("donde invertir", 3.5),
        ("comprar un piso", 2.5),
        ("aglutinar", 2.0),
        ("idealista.com", 4.5),
        ("fotocasa.es", 4.5),
        ("habitaclia.com", 4.5),
        ("pisos.com", 4.5),
        ("yaencontre.com", 4.5),
        ("analiza este anuncio", 4.2),
        ("analiza este piso", 4.0),
        ("precio de compra", 3.2),
        ("seguro de impago", 3.0),
        ("seguro de cobro", 3.5),
        ("alquiler por habitaciones", 2.8),
        ("precio del alquiler", 2.4),
        ("renta de alquiler", 2.4),
        ("comprar y alquilar", 3.5),
        ("para comprar y alquilar", 3.8),
        ("por cuanto podria alquilar", 3.8),
        ("en cuanto se alquila", 3.5),
        ("pisos en mente", 3.2),
        ("cual es el mejor", 2.5),
    ],
    "fiscalidad": [
        ("irpf", 4.0),
        ("hacienda", 3.2),
        ("aeat", 3.5),
        ("dgt", 3.5),
        ("consulta vinculante", 3.5),
        ("tributos", 3.2),
        ("v2457", 4.0),
        ("desgravacion", 3.5),
        ("desgravar", 3.5),
        ("declaracion de la renta", 3.5),
        ("reduccion fiscal", 3.8),
        ("reduccion del 50", 3.5),
        ("reduccion del 60", 3.5),
        ("deducir", 3.0),
        ("deducible", 3.0),
        ("amortizacion", 3.2),
        ("amortizar", 3.5),
        ("impuesto de sucesiones", 4.0),
        ("sucesiones", 3.0),
        ("donaciones", 2.8),
        ("isd", 3.5),
        ("retencion", 3.5),
        ("retener", 3.5),
        ("itp", 3.5),
        ("ajd", 3.5),
        ("valor de referencia", 3.5),
        ("impuesto", 2.8),
        ("impuestos", 2.8),
        ("fiscalidad", 3.5),
        ("fiscal", 2.5),
        ("residente fiscal", 2.5),
        ("irnr", 4.0),
        ("modelo 210", 4.0),
        ("impuesto sobre sociedades", 4.0),
        ("impuesto de sociedades", 4.0),
        ("sociedad patrimonial", 3.0),
        ("edav", 3.5),
        ("patrimonio", 2.2),
        ("plusvalia", 3.0),
        ("iva ", 2.5),
    ],
    "legal_arrendamientos": [
        ("lau", 3.8),
        ("ley 12/2023", 4.0),
        ("rdl 29/2026", 4.0),
        ("rdl 28/2026", 4.0),
        ("29/2026", 4.0),
        ("28/2026", 4.0),
        ("ley 11/2026", 4.0),
        ("decreto ley", 4.0),
        ("decreto-ley", 4.0),
        ("ultimo decreto", 4.0),
        ("cambios normativos", 3.5),
        ("derecho inmobiliario", 3.5),
        ("arrendamientos urbanos", 3.5),
        ("compraventa", 3.0),
        ("arras", 3.5),
        ("escritura", 2.8),
        ("escriturar", 2.8),
        ("vpo", 3.8),
        ("descalificacion", 3.8),
        ("vicios ocultos", 3.5),
        ("tanteo", 3.5),
        ("retracto", 3.5),
        ("adquisicion preferente", 3.5),
        ("rescindir", 3.5),
        ("mutuo acuerdo", 3.2),
        ("contrato de temporada", 3.8),
        ("contrato temporal", 3.5),
        ("subir la renta", 3.5),
        ("subir el alquiler", 3.5),
        ("subirle", 3.5),
        ("subida de renta", 3.5),
        ("tope que han puesto", 3.8),
        ("horquilla de referencia", 4.0),
        ("indice de referencia", 3.8),
        ("actualizar la renta", 3.5),
        ("actualizacion de renta", 3.5),
        ("proceso monitorio", 4.5),
        ("monitorio", 4.5),
        ("reclamacion", 3.0),
        ("recuperar la deuda", 3.5),
        ("mensualidades", 3.0),
        ("inkiocupa", 4.2),
        ("inquiokupa", 4.2),
        ("desocupacion", 4.2),
        ("desokupacion", 4.2),
        ("tasa de basuras", 3.8),
        ("tasas de basuras", 3.8),
        ("cedula de habitabilidad", 3.8),
        ("habitabilidad", 3.2),
        ("irav", 3.8),
        ("ipc", 2.8),
        ("adenda", 3.2),
        ("novacion", 3.2),
        ("no renovar", 3.5),
        ("no renovarle", 3.5),
        ("prorroga", 3.5),
        ("preaviso", 3.2),
        ("vence el contrato", 3.5),
        ("finalizar contrato", 3.5),
        ("recuperar la vivienda", 3.5),
        ("necesidad propia", 3.5),
        ("desistimiento", 3.5),
        ("se marcha antes", 3.0),
        ("fianza", 3.2),
        ("devolver la fianza", 3.5),
        ("garantia adicional", 3.2),
        ("desahucio", 4.0),
        ("impago", 3.5),
        ("impagos", 3.5),
        ("no paga", 3.5),
        ("sin pagar", 3.5),
        ("moroso", 3.5),
        ("burofax", 3.5),
        ("enervacion", 3.8),
        ("okupa", 4.0),
        ("okupacion", 4.0),
        ("vulnerabilidad", 3.5),
        ("conciliacion", 3.5),
        ("intermediacion", 3.2),
        ("gran tenedor", 4.0),
        ("zona tensionada", 3.5),
        ("serpavi", 3.8),
        ("comunidad de propietarios", 3.2),
        ("derrama", 3.0),
        ("estatutos", 2.8),
        ("vivienda turistica", 3.0),
        ("vivienda de uso turistico", 3.2),
        ("empadron", 2.5),
        ("contrato de alquiler", 2.5),
        ("clausula", 2.8),
        ("subarriendo", 3.2),
        ("cesion", 2.5),
        ("lph", 3.5),
        ("lec", 3.0),
    ],
}


EXPLICIT_CASE_SWITCH_PHRASES = (
    "otro asunto",
    "asunto distinto",
    "totalmente distinto",
    "cambiando de tema",
    "cambio de tema",
    "cambiando de asunto",
    "aparte de esto",
    "dejando esto aparte",
    "dejando eso aparte",
    "pasando a otro",
    "pasando a otra cosa",
    "otra consulta distinta",
    "nueva consulta",
    "otro caso",
    "otro tema",
    "tema nuevo",
    "nuevo tema",
    "asunto nuevo",
    "nuevo asunto",
    "caso nuevo",
    "nuevo caso",
    "sin relacion con",
    "nada que ver con lo anterior",
    "olvidemos lo anterior",
    "cambiemos de tema",
)

NEW_PROPERTY_INTRO_PHRASES = (
    "he encontrado un piso",
    "he encontrado una vivienda",
    "he visto un piso",
    "he visto una vivienda",
    "estoy mirando un piso",
    "estoy mirando pisos",
    "estoy mirando en",
    "he estado mirando en",
    "he estado estas",
    "estudiando mucho las zonas",
    "estoy pensando en comprar",
    "quiero comprar un piso",
    "quiero comprar otro piso",
    "para una primera inversion",
    "una pregunta: he encontrado",
    "tengo otra propiedad distinta",
)

CONCEPTUAL_QUESTION_PREFIXES = (
    "que es para ti",
    "que es ",
    "que son ",
    "que significa ",
    "a que llamas ",
    "a que te refieres con ",
    "explicame que es ",
    "me explicas que es ",
    "definicion de ",
    "como funciona ",
)

OPERATIONAL_ANAPHORA = (
    "zazume", "seguro", "bano", "agua", "bote", "desague", "inund", "averia",
    "emergencia", "urgencia", "incidencia", "gestor", "horario", "fin de semana",
    "fontaner", "parte", "ese piso", "esa vivienda", "este piso", "el inquilino",
)


def is_conceptual_question(user_input: str) -> bool:
    """Detecta preguntas breves de definición o concepto (ej. '¿qué es para ti hipotecas en paralelo?')."""
    norm = _norm(user_input).strip().lstrip("¿¡?!")
    if not norm or len(norm) > 220:
        return False
    return any(norm.startswith(p) or f" {p}" in norm for p in CONCEPTUAL_QUESTION_PREFIXES)


def score_domains(user_input: str) -> Dict[str, float]:
    """Puntúa cada uno de los 4 especialistas para un mensaje concreto."""
    norm = _norm(user_input)
    scores = {k: 0.0 for k in SPECIALIST_META.keys()}
    if not norm:
        return scores

    for domain, pairs in DOMAIN_SIGNALS.items():
        for phrase, weight in pairs:
            if phrase in norm:
                scores[domain] += weight

    # Desambiguar consultas cortas de código DGT (ej. V2457-25) -> fiscalidad
    if re.search(r"\bv\d{3,4}-\d{2}\b", norm):
        scores["fiscalidad"] += 4.5
    # Desambiguar referencias de artículos LIRPF vs LAU/LEC
    if re.search(r"\bart(?:iculo)?\.?\s*(?:21|22|23)\b", norm) and any(
        w in norm for w in ("irpf", "renta", "reduccion", "amortizacion", "deducir", "hacienda")
    ):
        scores["fiscalidad"] += 3.0
    if re.search(r"\bart(?:iculo)?\.?\s*(?:9|10|11|17|18|19|27|36|439)\b", norm):
        scores["legal_arrendamientos"] += 3.0

    return scores


def detect_case_switch(
    user_input: str,
    current_profile: Optional[Dict[str, Any]] = None,
    prev_specialists: Optional[List[str]] = None,
    new_scores: Optional[Dict[str, float]] = None,
    has_prior_turns: bool = False,
) -> Tuple[bool, str]:
    """
    Detecta de forma determinista cuándo el usuario abre un NUEVO caso/inmueble distinto
    al que se estaba tratando en la misma sesión, para limpiar `caso_actual` y evitar
    contaminación cruzada (ej. arrastrar 'no tienes seguro' o 'Zazume' a otra inversión).
    """
    if not has_prior_turns or not user_input:
        return False, ""

    norm = _norm(user_input).strip()
    if is_conceptual_question(user_input):
        # Una duda conceptual puntual no debe borrar ni contaminar el caso ni el perfil
        return False, ""

    # 1. Cambio explícito anunciado por el usuario ("Vamos por otro asunto totalmente distinto...")
    for phrase in EXPLICIT_CASE_SWITCH_PHRASES:
        if phrase in norm:
            return True, f"cambio_explicito:{phrase}"

    scores = new_scores if new_scores is not None else score_domains(user_input)
    prev = list(prev_specialists or [])
    profile = current_profile or {}

    # 2. El usuario presenta una nueva oportunidad/inmueble para comprar
    has_new_prop_intro = any(p in norm for p in NEW_PROPERTY_INTRO_PHRASES)
    if has_new_prop_intro:
        # Si veníamos de operativa (Zazume/avería) o ya había otro municipio/caso activo -> nuevo caso
        if prev == ["operativa_gestion"]:
            return True, "nuevo_inmueble_desde_operativa"
        prev_muni = _norm(str(profile.get("municipio_inmueble") or ""))
        if prev_muni and prev_muni not in norm:
            return True, "nuevo_inmueble_otra_ubicacion"
        if profile.get("hechos_caso") or profile.get("hechos_clave"):
            return True, "nueva_oportunidad_inmobiliaria"

    # 3. Salto desde una consulta puramente operativa (ej. Zazume/seguro) hacia inversión, fiscalidad o legal
    if prev == ["operativa_gestion"] and len(norm) >= 55:
        top_non_op = max(
            scores.get("inversion_financiacion", 0.0),
            scores.get("fiscalidad", 0.0),
            scores.get("legal_arrendamientos", 0.0),
        )
        op_score = scores.get("operativa_gestion", 0.0)
        mentions_prior_op = any(w in norm for w in OPERATIONAL_ANAPHORA)
        if top_non_op >= 4.0 and op_score < 2.0 and not mentions_prior_op:
            return True, "salto_desde_operativa_a_otro_dominio"

    return False, ""


def route_specialists(
    user_input: str,
    prev_specialists: Optional[List[str]] = None,
    case_switched: bool = False,
) -> Dict[str, Any]:
    """
    Selecciona 1 especialista principal y, si el caso es genuinamente híbrido,
    hasta 1 especialista secundario.
    """
    scores = score_domains(user_input)
    ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)
    top_id, top_score = ranked[0]
    second_id, second_score = ranked[1]

    # Pregunta o respuesta corta de seguimiento en el mismo caso (ej. 'op1', 'ambas', 'de donde sacas 1000€')
    # -> heredar especialistas activos del caso para no caer al fallback legal por error
    norm_input = _norm(user_input).strip()
    is_short_followup = (
        len(norm_input) <= 45
        or norm_input.startswith(("op1", "op2", "opcion 1", "opcion 2", "ambas", "la primera", "la segunda", "de donde sacas"))
    )
    inherit_threshold = 4.0 if is_short_followup else 3.0
    if not case_switched and prev_specialists and top_score < inherit_threshold:
        active = list(prev_specialists)[:2]
        # Si aun siendo seguimiento añade una señal secundaria clara (ej. usuario responde 'reducción fiscal'), incorporarla
        if top_score >= 2.2 and top_id not in active and len(active) < 2:
            # No mezclar operativa_gestion con otros dominios si el caso previo no era operativo
            if not (top_id == "operativa_gestion" and "operativa_gestion" not in active):
                active.append(top_id)
        return {
            "active_ids": active,
            "primary_id": active[0],
            "scores": scores,
            "inherited": True,
            "conceptual": is_conceptual_question(user_input),
        }

    # Si no hubo ninguna señal clara (ej. saludo o consulta muy abierta) -> Legal + Inversión en modo general ligero
    if top_score < 1.5:
        active = ["legal_arrendamientos"]
        return {
            "active_ids": active,
            "primary_id": active[0],
            "scores": scores,
            "inherited": False,
            "conceptual": is_conceptual_question(user_input),
        }

    active = [top_id]

    # Regla de aislamiento de Operativa: si el turno es claramente Operativa (ej. emergencia Zazume),
    # NO activar Legal/Fiscal/Inversión a menos que haya una señal muy fuerte (>= 5.0) de otro dominio.
    if top_id == "operativa_gestion":
        if second_score >= 5.0:
            active.append(second_id)
    else:
        # En Inversión / Fiscalidad / Legal sí permitimos casos híbridos (ej. Vallecas = Inversión + Fiscalidad),
        # pero NO metemos Operativa como secundario salvo señal muy clara (>= 5.0)
        if second_id == "operativa_gestion":
            if second_score >= 5.0:
                active.append(second_id)
        elif second_score >= 3.0 and second_score >= top_score * 0.30:
            active.append(second_id)

    # Si es seguimiento del mismo caso (no cambio de caso) y el especialista previo principal es complementario
    # (ej. Turno 1 era Inversión Vallecas y Turno 2 el usuario contesta mencionando IRPF/habitaciones),
    # mantener el vínculo híbrido (máximo 2 especialistas).
    if not case_switched and prev_specialists and not is_conceptual_question(user_input):
        prev_primary = prev_specialists[0]
        if prev_primary not in active and prev_primary != "operativa_gestion" and len(active) < 2:
            # Solo heredar si el turno actual es una respuesta de seguimiento (no una pregunta autónoma totalmente nueva)
            if len(_norm(user_input)) < 320 and prev_primary in ("inversion_financiacion", "fiscalidad", "legal_arrendamientos"):
                active.append(prev_primary)

    return {
        "active_ids": active[:2],
        "primary_id": active[0],
        "scores": scores,
        "inherited": False,
        "conceptual": is_conceptual_question(user_input),
    }


def format_specialists_badge(active_ids: List[str]) -> str:
    """Devuelve una etiqueta legible para la UI y el log QA (ej. '📈 Inversión y Financiación · 🧾 Fiscalidad Inmobiliaria')."""
    labels = []
    for sid in active_ids or []:
        meta = SPECIALIST_META.get(sid)
        if meta:
            labels.append(f"{meta['icon']} {meta['label']}")
    return " · ".join(labels) if labels else "⚖️ Asesor Inmobiliario Integral"


def get_priority_kb_folders(active_ids: List[str]) -> Tuple[str, ...]:
    """Devuelve las carpetas prioritarias de knowledge_base para los especialistas activos."""
    folders: List[str] = []
    for sid in active_ids or []:
        meta = SPECIALIST_META.get(sid)
        if not meta:
            continue
        for f in meta.get("priority_folders", ()):
            if f not in folders:
                folders.append(f)
    return tuple(folders)


def build_specialist_prompt_section(active_ids: List[str], conceptual: bool = False) -> str:
    """Compone dinámicamente las instrucciones exclusivas de los especialistas activos en este turno."""
    blocks = []
    for sid in active_ids or ["legal_arrendamientos"]:
        meta = SPECIALIST_META.get(sid)
        if meta:
            blocks.append(meta["prompt"].strip())

    if conceptual:
        blocks.append(
            "## MODO PREGUNTA CONCEPTUAL / DEFINICIÓN DIRECTA\n"
            "El usuario está preguntando por el significado o funcionamiento de un concepto concreto del sector "
            "(ej. 'hipotecas en paralelo', 'IRAV', 'ROCE', 'enervación').\n"
            "- Responde de forma **directa, experta y clara** desde la primera frase usando la acepción real del sector inmobiliario español.\n"
            "- Explica cómo funciona en la práctica, sus riesgos/matices clave y pon un ejemplo breve.\n"
            "- NO fuerces un 'Resumen de tu caso' artificial ni hagas preguntas de triaje innecesarias si solo pide entender el concepto."
        )

    return "\n\n".join(blocks)
