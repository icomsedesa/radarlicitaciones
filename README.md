# Radar de Licitaciones

PoC del buscador propio de licitaciones públicas argentinas (alternativa a Falcontenders). Ver el plan completo: `docs/plan-licitaciones.html` (también publicado como artifact: https://claude.ai/artifact/MTaSoSVbHf63AtN26d4xMn).

## Fuentes conectadas

| Fuente | Jurisdicción | Formato | Renglones (líneas)? |
|---|---|---|---|
| COMPR.AR | Nación (bienes/servicios) | CSV propio (ONC) | Sí, on-demand por proceso (`src/backfill_items.py`, vía Playwright) |
| BAC | CABA | OCDS 1.1 | Sí, incluidos en la carga masiva |
| PBAC | Provincia de Buenos Aires | Scraping (ASP.NET postback) | No — PBAC no publica renglones estructurados, solo dentro del PDF del pliego |
| Mendoza (Provincia) | Provincia de Mendoza y dependencias (ministerios, hospitales, áreas dptales. de salud, Poder Judicial) | Dataset OCDS 1.1 abierto (histórico, con adjudicaciones) + buscador en vivo (Playwright, vigentes) | Sí, incluidos en el dataset histórico (11.412 renglones) |
| Mendoza (OSEP) | Provincia de Mendoza — Obra Social de Empleados Públicos | Buscador en vivo (Playwright) | No |
| PAMI | Nación — INSSJP, Nivel Central | HTML estático (sin login) + **Actas de Apertura públicas con todas las ofertas recibidas** | No (pero sí trae comparativas — ver abajo) |
| PAMI (UGL) | Nación — INSSJP, 38 Unidades de Gestión Local (todo el país) | Buscador AJAX propio (`includes/compras.php`, POST simple, sin Playwright) | No |
| PAMI (Efectores) | Nación — INSSJP, Gerencia de Efectores Sanitarios Propios (hospitales operados por PAMI) | Igual buscador AJAX que UGL | No |
| Muni San Miguel | GBA norte | HTML propio (`/pliegos/`) + PDFs | No (fecha de apertura y expediente solo están dentro de los PDF, sin parsear todavía) |
| Muni La Matanza | GBA oeste | Boletín Municipal mensual en PDF (texto real) | No |
| Muni Campana | GBA norte | SIBOM (boletín oficial provincial compartido) | No |
| Muni Vicente López | GBA norte | Tabla real, renderizada por JS (Playwright) | No |
| Muni San Andrés de Giles | Interior bonaerense | HTML propio, página que se sobrescribe | No |
| Muni Chivilcoy | Interior bonaerense | HTML propio, una licitación a la vez | No |
| Muni Quilmes | GBA sur | HTML propio server-side, histórico completo 2000-2026 (sin nada desde fines de 2024) | No |
| Muni Morón | GBA oeste | Portal RAFAM, tabla HTML server-side, histórico 2021-2026 | No |
| Muni Tres de Febrero | GBA oeste | HTML propio (`<h3>`+`<p>` regular), por año | No |
| Muni Florencio Varela | GBA sur | HTML simple → PDF con texto real, solo lo vigente (4 licitaciones) | No |
| Muni Escobar | GBA norte | WordPress, posts individuales con permalink predecible | No |
| Muni Moreno | GBA oeste | API JSON abierta + páginas de detalle, texto muy regular | No |
| Muni Avellaneda | GBA sur | HTML propio server-side, histórico completo (862 tarjetas) | No |
| Muni Ituzaingó | GBA oeste | Boletín Oficial mensual en PDF a dos columnas | No |
| Muni Lomas de Zamora | GBA sur | Boletín Oficial vía AJAX (ASP.NET PageMethod) + PDFs con texto real | No |
| Muni Berazategui | GBA sur | Listado vía Playwright + PDFs con patrón muy regular (expediente, apertura, presupuesto) | No |
| Muni San Isidro | GBA norte | Páginas individuales por licitación (numeración forzada, sin índice) | No |
| Muni General Rodríguez | GBA oeste | HTML propio server-side, listados actuales + pasadas | No |
| Muni Lanús | GBA sur | HTML propio server-side, paginado por año (2020-2026) | No |
| Muni General San Martín | GBA norte | SIBOM (boletín oficial provincial compartido) | No |
| Muni Capitán Sarmiento | Interior bonaerense | SIBOM | No |
| Muni San Vicente | GBA sur | SIBOM | No |

Investigados y **sin fuente digital viable hoy**: Tigre, Malvinas Argentinas, Esteban Echeverría, Ezeiza, José C. Paz, y (con reservas — sitio muy inestable) Hurlingham; Almirante Brown también se recomienda descartar (boletines 100% escaneados, sin licitaciones estructuradas); Pilar y Merlo están en SIBOM pero sus boletines no mencionan licitaciones (posible migración a otro sistema no identificado); San Fernando tiene portal de proveedores con login (CUIT) y su Boletín en PDF tiene muy bajo rendimiento por redacción irregular. Ver hallazgos abajo.

**Interior de la provincia (fuera de GBA): sin explorar todavía**, más allá de San Andrés de Giles, Chivilcoy y Capitán Sarmiento. SIBOM tiene `city_id` para los ~135 partidos de la provincia (`src/connectors/municipios/sibom.py`, reutilizable), así que sumar más municipios del interior es en gran parte cuestión de probar cada `city_id` contra el conector genérico — pendiente de una pasada cuando haya pedido concreto del área comercial.

## Comparativas (ofertas de todos los oferentes, no solo el ganador)

Nueva tabla `licitacion_ofertas` (independiente de `licitacion_items`/renglones): guarda, por licitación, quién ofertó, CUIT, fecha de la oferta y monto cotizado — se ve en el detalle de cada licitación como sección "Comparativas — ofertas recibidas" cuando hay datos.

**Hallazgo clave: PAMI publica esto públicamente, sin login.** Su "Cuadro de Actas de Apertura" (`prestadores.pami.org.ar/result.php?c=7-1-3&par=1`) linkea, por expediente, un PDF con **todas** las ofertas recibidas (razón social, CUIT, fecha/hora de recepción, precio) — no solo la adjudicataria. `src/connectors/pami.py` lo parsea con `pdfplumber.extract_tables()` (la tabla tiene grilla real; el texto plano mezclaba el encabezado multi-línea con la primera fila de datos, dando nombres de proveedor corruptos — hubo que cambiar de `extract_text()` a `extract_tables()`). Con esto se cargaron 271 ofertas reales sobre 145 procesos ya abiertos, con competidores y precios de insumos médicos (implantes cocleares, válvulas, neuroestimuladores, etc.) — exactamente el tipo de dato que motivó pedir esto para COMPR.AR/BAC, pero público.

**COMPR.AR nacional NO expone lo mismo sin login.** Se verificó: la página pública de un proceso adjudicado (`VistaPreviaPliegoCiudadano.aspx`) solo muestra el "Documento contractual por proveedor" (la adjudicataria, dato que igual ya se tiene vía `Adjudicaciones.csv`) — no hay una sección tipo "Acta de Apertura" con todas las ofertas. Para ver las ofertas perdedoras hace falta la cuenta de proveedor logueada, como originalmente se planteó.

**PAMI tiene tres organizaciones de compras independientes**, cada una con su propio buscador: **Nivel Central** (HTML estático, la que ya tenía Actas de Apertura públicas), **UGL** (38 Unidades de Gestión Local — una por provincia/región, cubren todo el país) y **Gerencia de Efectores Sanitarios Propios** (los hospitales que PAMI opera directamente). UGL y Efectores comparten un buscador AJAX propio (`includes/compras.php`, POST simple con `par=2`/`par=3` — no hace falta Playwright) que devuelve **todos** los resultados en una sola respuesta, sin paginar (1062 procesos "en curso" en UGL al conectarlo). Dos particularidades: (1) el servidor no declara charset en el header, así que hay que forzar `resp.encoding = "utf-8"` o `requests` asume ISO-8859-1 y rompe los acentos; (2) el HTML de la grilla tiene un `<tr>` roto (una apertura sin cierre, duplicada) justo antes de la primera fila de datos, que descoloca el árbol de `BeautifulSoup` — se resolvió con regex directo sobre las celdas en vez de confiar en el parseo de filas. UGL y Efectores no tienen "Actas de Apertura" propio como Nivel Central — no se pudo confirmar comparativas públicas ahí todavía.

### Credenciales de portales (COMPR.AR/BAC) — arquitectura de seguridad

Para poder automatizar el login a COMPR.AR/BAC sin que las contraseñas queden en el código ni pasen por acá:

- **`src/secrets_store.py`**: cifrado simétrico (Fernet/`cryptography`). La clave vive en `data/.secret.key`, autogenerada la primera vez, fuera de git (`data/` ya está en `.gitignore`). Sin esa clave los valores cifrados son inútiles — si se pierde el archivo, hay que volver a cargar las credenciales.
- **Tabla `credenciales_portal`**: `usuario` + `password_cifrada` (BLOB), nunca texto plano.
- **`/configuracion`**: pantalla donde el usuario carga usuario/contraseña de cada portal *él mismo* — nunca se escriben acá. Como todo el sitio, queda detrás del login con Google (ver "Login" más abajo). La contraseña guardada nunca se vuelve a mostrar, solo "configurado desde [fecha]".

Pendiente (siguiente paso): el conector que efectivamente use estas credenciales para loguearse en COMPR.AR/BAC vía Playwright y traer las ofertas — antes de construirlo hace falta ver la estructura real de esa pantalla logueada (no es posible sin la cuenta), así que el paso siguiente es que alguien de Icom se loguee y comparta capturas de la vista de ofertas post-apertura, igual que se hizo con Falcontenders.

## Buscador web

Marca IcomSalud aplicada (`static/`: logo, isotipo/favicon, colores). Fuentes, "Con renglones" y "Vigentes hoy" son pastillas-filtro (no dropdown/checkbox); cada fuente tiene su color y se repite igual en la columna Fuente de la tabla. Columna "Faltan" con semáforo rojo/amarillo/verde/gris según cuánto falta para la apertura (`app.py:_texto_faltante`), con pastillas para filtrar por ese bucket y filtros de fecha desde/hasta. El link "↗" junto al título va al portal oficial cuando se conoce (BAC siempre; COMPR.AR solo en los procesos ya procesados por `backfill_items`, que captura la URL real al scrapear los renglones; PBAC no tiene URL de detalle sin sesión, así que linkea al listado general).

Pendiente conocido: los renglones de COMPR.AR cargados en la primera corrida de `backfill_items` (antes de que capturara la URL) no tienen link oficial — se completa solo, corriendo `backfill_items` de nuevo, con procesos nuevos.

**Terminología**: lo que se ve en la tabla son **procesos** (licitaciones, concursos de precios, compulsas, etc.) — todos los conteos (pastillas, "Mostrando X de Y", palabras clave) se refieren a procesos. Distinto son los **renglones**: los artículos/ítems puntuales dentro de un proceso, que es en definitiva lo que importa para decidir si ofertar o no.

**Toggle Documentos / Renglones** (arriba del buscador, junto al campo de texto): cambia la vista completa, no solo una columna.
- **Documentos** (por defecto): una fila por proceso, como hasta ahora.
- **Renglones**: una fila por renglón (`app.py:_buscar`, join con `licitacion_items`). La búsqueda de texto en esta vista busca en la descripción/código del renglón (y en el N° de proceso), no en el título del proceso — para encontrar el artículo puntual aunque el proceso tenga un título genérico ("Adquisición de insumos varios") que no lo mencione. El contador "Mostrando X de Y" pasa a contar renglones. El pill "Con renglones" no aplica acá (cada fila ya es un renglón) y se oculta dinámicamente.

## Hallazgos importantes del recorrido (para no repetir la investigación)

- **COMPR.AR no trae renglones en su CSV masivo.** Los ítems de cada proceso ("Detalle de productos o servicios") solo existen en la página individual del proceso en comprar.gob.ar, detrás de un buscador ASP.NET/DevExpress. `src/connectors/comprar_ar_items.py` lo resuelve con Playwright (headless). Por el volumen, `backfill_items.py` solo trae renglones de licitaciones **vigentes** (apertura entre hoy y +180 días — ese límite superior existe porque el CSV de la ONC tiene errores de carga propios, con años como "2099" o "3015" usados como placeholder).
- **El CSV masivo de COMPR.AR está desfasado ~6 semanas** (última actualización: 3-ago-2026 al momento de escribir esto) — para cuando se publica, la enorme mayoría de los procesos que trae ya cerraron. De ~25 procesos que parecían "vigentes" en la carga, solo 1 lo era realmente tras descartar fechas basura. **Ya resuelto**: `src/connectors/comprar_ar_live.py` scrapea el buscador en vivo de comprar.gob.ar filtrando por Estado="Publicado" (mismo mecanismo de Playwright que los renglones) y `src/refresh_live.py` actualiza el estado/fecha real de lo que ya está en la base, sumando lo que el CSV todavía no tiene. Ojo con la paginación de ese buscador: el paginador solo muestra ~10 números a la vez con un link "..." que en realidad apunta a la página siguiente (no "revela más") — el total real de páginas hay que calcularlo con el conteo de "Se han encontrado (N) resultados" del encabezado, no contando los links visibles.
- **El recurso `bac_anual.json` de BAC está mal etiquetado**: pese a actualizarse a diario, sus ~23.000 releases son TODOS de 2022 (bug del lado de CABA, no nuestro). El conector usa en cambio `bac_anual.csv` ("Buenos Aires Compras - Anual"), que sí trae datos de 2026 reales. Limitación conocida: por ser un CSV ya compilado (no el release-level `tender.csv` de 620MB), procesos con más de un renglón solo muestran el primero.
- **El paginador del buscador en vivo de COMPR.AR es engañoso**: solo muestra ~10 números de página con un link "..." que en realidad apunta a la página siguiente (no "revela más" páginas). Contar los links visibles del paginador da un total incorrecto — hay que leer el conteo real del encabezado "Se han encontrado (N) resultados" y calcular las páginas a partir de ahí (`comprar_ar_live._total_paginas`).
- **La columna "Etapa" del CSV masivo de COMPR.AR (Única/Múltiple) no es un estado real** — se guardaba por error como `estado`, mezclándose visualmente con "Publicado" (que sí viene del buscador en vivo). Corregido: el CSV masivo ya no completa `estado`, queda en null hasta que `refresh_live` lo actualiza con el dato real.
- **Resultado de correr `refresh_live` por primera vez**: de 128.951 procesos en el CSV masivo, solo 467 están realmente "Publicado" (abiertos) hoy — confirma que casi todo el volumen del CSV es historial cerrado, no oportunidades vigentes.
- **El "active" de BAC no equivale al "Publicado" de COMPR.AR.** Hay procesos BAC con `estado="active"` y fecha de apertura ya pasada — ese campo en OCDS refleja que el registro sigue en trámite, no que siga aceptando ofertas. Por eso el orden por defecto del buscador prioriza por la fecha real (bucket de urgencia), no por `estado`, que significa cosas distintas según la fuente.
- **Bug repetido en dos conectores**: tanto `comprar_ar_live.py` como `pbac.py` usaban un selector de filas (`find_all("tr")` / `locator("tr")`) que también agarraba las filas de la tabla ANIDADA dentro del renglón de paginación, colando registros basura (`numero_proceso` = "1", "...", etc.). Se corrigió restringiendo a filas hijas directas (`:scope > tbody > tr` en BeautifulSoup, `> tbody > tr` en Playwright) más una validación de que el número de proceso tenga guiones.
- **Ningún municipio tiene un sistema de compras online como Nación/CABA/Provincia.** Investigación sobre 11 municipios del GBA + interior bonaerense (ver `docs/plan-licitaciones.html`): ninguno tiene tabla HTML con paginación tipo "sistema de compras". Los 3 que sí se pudieron incorporar:
  - **San Miguel**: página única acumulando TODO el histórico 2020-2026 (535 licitaciones) agrupadas por heading + links a PDFs, sin tabla. Sin fecha de apertura en el HTML.
  - **La Matanza** (el municipio más poblado de la provincia): sin sistema de compras propio (el único link es un PDF muerto de 2017) — la fuente real es el **Boletín Municipal mensual en PDF** (texto real, no escaneado), con un patrón de redacción muy regular ("Llámase a Licitación Pública Nº X/AAAA, para el día...") que se parsea con regex vía `pdfplumber`, incluyendo fecha de apertura y monto real.
  - **Campana**: su página propia de compras está casi vacía (1 licitación cargada a mano) — la fuente real es **SIBOM** (`sibom.slyt.gba.gob.ar`), una plataforma que comparten decenas de municipios bonaerenses para su Boletín Oficial. Cada boletín trae el texto completo de todos sus decretos en una sola página (no hace falta abrir cada decreto aparte); se filtra por la palabra "licitación" entre todo tipo de actos administrativos. El conector (`src/connectors/municipios/sibom.py`) es genérico por `city_id`, reutilizable para cualquier otro municipio que use SIBOM.
  - **San Isidro** quedó pendiente pese a tener los mejores datos individuales (expediente, fecha de apertura, PDFs) porque el índice de licitaciones vigentes del sitio da 404, y ni la búsqueda numérica de URLs ni el portal de Boletín Oficial (bloqueado a bots headless, aunque responde a `curl` simple) permiten descubrir de forma confiable qué licitaciones 2025/2026 existen.
  - **Vicente López**: la tabla de "Consulta de pliegos" (`ventadepliegos.php`) tiene columnas reales (Contratación, Número, Año, Objeto, Presupuesto, Fecha de Apertura) pero se llena por JS — con `requests` da vacía, hace falta Playwright. Resultado: el mejor de los 6 municipios conectados, 10 licitaciones abiertas con fecha y monto reales.
  - **San Andrés de Giles**: página propia con patrón de texto regular ("Llámese a Licitación Pública Nº X/AAAA... Presupuesto Oficial... Apertura de Ofertas..."), parseable con regex. Al momento de conectarla, la página no se había actualizado desde marzo de 2025 — sigue siendo la única fuente del municipio, solo que desactualizada.
  - **Chivilcoy**: mismo patrón de página única que se sobrescribe con cada llamado nuevo; regex sobre un formato de texto también regular ("APERTURA DE PROPUESTAS: Día... Hora...", "PRESUPUESTO OFICIAL: $...").
  - **Quilmes**: histórico completo 2000-2026 en HTML server-side (500+ links), con página de detalle propia por licitación — pero nada publicado desde fines de 2024, es una fuente viva y bien hecha que el municipio dejó de alimentar.
  - **Morón**: portal RAFAM (software de gestión financiera que comparten varios municipios bonaerenses), tabla HTML estática sin paginación. Algunas filas traen el número de licitación vacío en origen (dato faltante real, no bug del scraper) — se descartan.
  - **Tres de Febrero**: páginas por año con patrón `<h3>`+`<p>` muy regular (objeto, presupuesto, fecha de apertura, expediente, decreto).
  - **Florencio Varela**: solo lo vigente (4 licitaciones al conectarlo), HTML simple con links directos a PDF con texto real y patrón muy regular.
  - **Moreno**: la fuente más rica de todas — una **API JSON abierta** (`moreno.gob.ar/services/noticias/list.php?list_last_id=N`, paginable) con una noticia por licitación, y cada noticia trae MOTIVO/EXPEDIENTE/PRESUPUESTO OFICIAL/APERTURA DE OFERTAS en texto muy regular.
  - **Avellaneda** (mda.gob.ar): 862 tarjetas HTML con todo el histórico en una sola página — el número, objeto y fecha del decreto ya están en el listado mismo, sin necesidad de abrir el PDF "Nota" (que sí tendría fecha de apertura, no parseado todavía).
  - **Ituzaingó**: Boletín Oficial mensual en PDF, pero **a dos columnas** — `extract_text()` de pdfplumber intercala líneas de ambas columnas y arma frases sin sentido; hubo que recortar cada página por la mitad (`page.crop(...)`) y extraer columna por columna. Rendimiento más bajo que los demás (solo 2 licitaciones en las primeras pruebas, con descripciones a veces demasiado largas por partes irregulares del boletín).
  - **Lomas de Zamora**: el Boletín Oficial se sirve por un endpoint ASP.NET PageMethod (`POST .../BoletinOficial.aspx/getHTMLs` con `{subseccion: id_del_año}`, respuesta `{"d": "<html>"}`) — reproducible sin browser una vez encontrado el id de "subseccion" por año en el HTML de la página. La fecha de apertura casi siempre figura como "a determinar" en el decreto de llamado, así que queda en `None` la mayoría de las veces.
  - **Berazategui**: el listado se carga por AJAX (WordPress/WPBakery, requiere nonce, no vale la pena replicarlo a mano) — se usa Playwright solo para levantar los links, pero el PDF de cada licitación sigue un patrón de URL predecible (`/descargas/licitaciones/{año}/licitacion-publica-{numero}-{año}.pdf`) que permite bajarlo directo sin pasar por la página intermedia. Algunos números "vecinos" al rango vigente devuelven HTML de error en vez de PDF (`No /Root object!` al abrir con pdfplumber) — normal, no todos los números están publicados.
  - **San Isidro** (resuelto, era el más difícil): el índice `/tramites-y-servicios/compras` sigue devolviendo 404 y no hay sitemap ni buscador accesible sin login, pero cada licitación vive en una página individual con path predecible (`/tramites-y-servicios/licitación-pública-nºN`, con o sin guion antes del número — ambas variantes conviven) y devuelve 404 real cuando el número no existe. Sin índice, se fuerza la numeración en un rango (continua, no reinicia por año) y se detecta la existencia por status code. Cada página trae una tabla HTML simple (`<strong>Etiqueta</strong>` / valor) con Expediente, Objeto, Presupuesto, Fecha y Horario de apertura.
  - **General Rodríguez**: HTML estático sin JS, con páginas de listado separadas para "actuales" y "pasadas" (`/licitaciones/` y `/licitaciones/pasadas`) — cada licitación es un bloque secuencial `<h3>` (título+objeto) seguido de `<p><b>Fecha de apertura</b></p>` dentro de un `<section>` común, sin contenedor propio por licitación.
  - **Lanús**: tras un error 525 de Cloudflare en un intento anterior, el sitio volvió a estar disponible. Tiene un listado HTML server-side con categorías por año (`/documentos-oficiales?categoria=N&page=M`, un id de categoría distinto por año de "Licitaciones Públicas", de 2020 a 2026) y tarjetas `<article>` con `.volanta` (número + fecha de apertura), `<h3>` (objeto) y link de descarga. Algunas tarjetas son "Circulares" aclaratorias sobre una licitación ya cargada, no llamados nuevos — se prioriza quedarse con la versión del llamado original cuando existen ambas.
  - **General San Martín**: usa SIBOM (city_id=57) igual que Campana — funciona bien (37+ licitaciones), aunque la `descripcion` incluye metadata del decreto sin limpiar (fecha de publicación, tags de búsqueda) además del objeto real.
  - **Capitán Sarmiento y San Vicente**: se suman a la lista de municipios que sí publican licitaciones reconocibles en su boletín SIBOM (a diferencia de Tigre, Malvinas Argentinas, Esteban Echeverría, Ezeiza, José C. Paz, Hurlingham, Pilar y Merlo, probados contra SIBOM en esta misma ronda y sin resultado).
- **Varios sitios municipales tienen la cadena de certificados SSL incompleta** (falta el certificado intermedio) — funcionan con `curl` (usa el almacén de certificados del SO) pero fallan con `requests` de Python (usa `certifi`, más estricto). Se resuelve con `verify=False` en esos conectores puntuales (Tres de Febrero, Moreno, Avellaneda, Lomas de Zamora, Berazategui, San Isidro, General Rodríguez, Lanús) — son fuentes públicas de solo lectura, sin dato sensible en juego.
- **SIBOM cubre prácticamente toda la provincia**: la lista de ciudades (`sibom.slyt.gba.gob.ar/cities`) tiene `city_id` para los ~135 partidos bonaerenses, GBA e interior por igual — no solo los que ya probamos. El conector genérico (`src/connectors/municipios/sibom.py`) sirve para cualquiera de ellos; el trabajo pendiente es solo probar cada `city_id` y ver si ese municipio en particular usa el boletín para publicar licitaciones (muchos no lo hacen, como se ve en la lista de "sin fuente viable" de arriba).
- **Mendoza usa el mismo software COMPRAR que la Nación** (misma versión de sistema, mismos ids de control ASP.NET `ctl00_CPH1_ddlEstadoProceso` / `ctl00_CPH1_GridListaPliegos`, mismo valor "Publicado"=6, misma paginación `__doPostBack('...GridListaPliegos','Page$N')`) — hallazgo que permitió adaptar `comprar_ar_live.py` casi directo. Dos particularidades: (1) la página de búsqueda (`BuscarAvanzado2.aspx`) redirige al home si no se entra por el botón "BÚSQUEDA DE PROCESOS" del home (requiere un paso previo de "calentamiento" de sesión vía `__doPostBack`); (2) la grilla trae una columna extra de monto estimado que el buscador nacional no tiene.
  - **Mendoza Provincia** además tiene un dataset abierto real ("Contrataciones Abiertas Mendoza", `datosabiertos-compras.mendoza.gov.ar`) en **OCDS 1.1 sin aplanar** (no un CSV compilado como el `bac_anual.csv` de CABA) — cada release trae tender + planning + awards + contracts completos, **incluyendo renglones y adjudicaciones con proveedor y monto real**, sin necesitar backfill aparte vía Playwright. Como todo dataset masivo, está desfasado (el archivo más reciente llega hasta enero 2026) — se complementa con el buscador en vivo para lo realmente vigente hoy. `buyer.name` en el dataset ya identifica muchísimas dependencias de salud (hospitales, áreas departamentales de salud, Ministerio de Salud) sin necesitar un conector separado por cada una.
  - **OSEP (Obra Social de Empleados Públicos de Mendoza)** — `comprarosep.mendoza.gov.ar` — es un **deployment separado** del portal provincial (versión de software distinta, v5 vs v1.0.5), sin dataset abierto propio, pero con el mismo buscador en vivo (grilla de 7 columnas, sin monto, igual a la nacional). Muy relevante para IcomSalud: compra insumos médicos directos (catéteres, stents, prótesis, implantes cocleares), no solo servicios administrativos.

## Setup

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m playwright install chromium
```

## Cargar datos

```
.venv\Scripts\python -m src.ingest --rapido   # carga acotada, rápida, para probar
.venv\Scripts\python -m src.ingest            # carga completa (COMPR.AR + BAC completos, PBAC 5 páginas)
.venv\Scripts\python -m src.refresh_live      # estado real contra los buscadores en vivo (COMPR.AR, Mendoza, OSEP), unos minutos
.venv\Scripts\python -m src.backfill_items    # renglones de las que quedaron con estado "Publicado"
```

`refresh_live` es el paso que soluciona el desfasaje del CSV masivo (ver más abajo) — conviene correrlo después de cada `ingest` y antes de `backfill_items`.

Guarda todo en `data/licitaciones.db` (SQLite local) salvo que estén definidas `TURSO_DATABASE_URL`/`TURSO_AUTH_TOKEN` (ver "Deploy" abajo), en cuyo caso escribe directo en la base remota. Los CSV/JSON descargados se cachean en `data/<fuente>/` — borrar esa carpeta para forzar una nueva descarga.

## Correr la app

```
.venv\Scripts\python app.py
```

Abre http://localhost:5000. Todo el sitio pide login con Google (ver sección "Login con Google" más abajo) — sin `GOOGLE_CLIENT_ID`/`GOOGLE_CLIENT_SECRET` definidos, queda inaccesible (falla cerrado).

## Login con Google

Todo el sitio (no solo `/configuracion`) requiere iniciar sesión con una cuenta de Google Workspace `@icomsalud.com.ar` (constante `DOMINIO_PERMITIDO` en `app.py`). Es un panel colaborativo: no hay roles ni distinción entre usuarios — cualquiera con cuenta del dominio ve y edita exactamente los mismos datos (palabras clave, credenciales de portales, etc.), todo compartido vía la base.

**Crear el OAuth Client ID (una sola vez, lo hace quien administre el proyecto de Google Cloud de Icom):**

1. [Google Cloud Console](https://console.cloud.google.com/) → crear o elegir un proyecto → **APIs & Services > OAuth consent screen**: tipo "Interno" si el workspace lo permite (restringe automáticamente a `@icomsalud.com.ar`) o "Externo" en modo producción (en ese caso la restricción de dominio la hace igual la app, verificando el claim `hd` del token de Google — ver `auth_callback` en `app.py`).
2. **APIs & Services > Credentials > Create Credentials > OAuth client ID**, tipo "Web application".
3. **Authorized redirect URIs**: agregar `https://<tu-dominio-de-vercel>/auth/callback` y, para desarrollo local, `http://localhost:5000/auth/callback`.
4. Copiar el **Client ID** y **Client secret** generados → van como `GOOGLE_CLIENT_ID` y `GOOGLE_CLIENT_SECRET` en `.env` local, Vercel (Project Settings > Environment Variables) y no hace falta en GitHub Actions (la ingesta no sirve páginas web, no necesita login).

## Deploy (Turso + Vercel + GitHub Actions)

La app en sí (`app.py`) es de solo lectura sobre la base — liviana, ideal para una función serverless. La ingesta (scrapers, varios con Playwright, algunos tardan minutos) no lo es, así que se separan en dos piezas:

- **Turso** (SQLite remoto, compatible con el mismo SQL que ya usamos) como base de datos accesible por red, en vez del archivo local.
- **Vercel** sirve solo la app de lectura (`api/index.py` reexpone la `app` de Flask; `vercel.json` enruta todo el tráfico ahí).
- **GitHub Actions** (`.github/workflows/ingesta.yml`) corre la ingesta completa en un horario (cron diario) — Chromium/Playwright no tiene problema corriendo ahí, a diferencia de Vercel.

### Variables de entorno (las mismas en los tres lugares: `.env` local, Vercel, y secrets de GitHub Actions)

| Variable | Para qué |
|---|---|
| `TURSO_DATABASE_URL` | URL de la base (`libsql://...`) — se obtiene al crear la base en Turso |
| `TURSO_AUTH_TOKEN` | Token de esa base puntual (no el token de organización — ese es más sensible, no debería vivir en ningún deploy) |
| `FLASK_SECRET_KEY` | Firma las cookies de sesión — **fija**, si no se define se autogenera en disco local (sirve para dev, no para Vercel: ahí el disco no persiste entre invocaciones y cada arranque frío invalidaría las sesiones activas) |
| `SECRETS_ENCRYPTION_KEY` | Cifra las credenciales de portales guardadas en `/configuracion` — igual de fija que la anterior; si cambia, las credenciales ya guardadas quedan indescifrables para siempre |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | Login con Google (ver sección "Login con Google" arriba) — solo hace falta en local y en Vercel, no en GitHub Actions |

`FLASK_SECRET_KEY` y `SECRETS_ENCRYPTION_KEY` se generan una sola vez (`python -c "import os,base64; print(base64.urlsafe_b64encode(os.urandom(32)).decode())"` y `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` respectivamente) y de ahí en más se copian tal cual a cada lugar — nunca se regeneran salvo que se quiera invalidar todo a propósito.

### Pasos para el primer deploy

1. **Turso**: crear la base (ya hecho para este proyecto — `radar-licitaciones` en la organización de Icom). Si hay que rehacerla: `POST /v1/organizations/{org}/databases` de la [API de Turso](https://docs.turso.tech/api-reference), con un token de organización (Settings de Turso > API Tokens).
2. **Migrar los datos ya cargados** (evita tener que re-scrapear todo desde cero): `.venv\Scripts\python -m src.migrar_a_turso` — copia todo lo que haya en `data/licitaciones.db` a Turso, preservando los `id` (para que renglones/comparativas sigan apuntando a la licitación correcta).
3. **Vercel**: desde vercel.com, "Add New… > Project", importar este repo de GitHub. En Project Settings > Environment Variables, cargar las 6 variables de la tabla de arriba (incluidas `GOOGLE_CLIENT_ID`/`GOOGLE_CLIENT_SECRET`, con el redirect URI de Google apuntando a esta misma URL de Vercel + `/auth/callback`). Deploy.
4. **GitHub Actions**: en el repo de GitHub, Settings > Environments > crear uno llamado `radar` (el workflow ya apunta ahí) > **Environment secrets** (no "Environment variables" — esas quedan en texto plano y visibles para cualquiera con acceso al repo) > cargar `TURSO_DATABASE_URL` y `TURSO_AUTH_TOKEN`. El workflow ya programado corre solo desde ahí (o se puede disparar a mano desde la pestaña "Actions").

## Estado

Prueba de concepto (Fase 1-2 del plan, más una primera expansión fuera del alcance original): ingesta, normalización, búsqueda (por proceso y por renglón) y comparativas funcionando de punta a punta con datos reales. **30 fuentes conectadas**: Nación (COMPR.AR), CABA (BAC), Provincia de Buenos Aires (PBAC), Provincia de Mendoza (+ OSEP), PAMI (Nivel Central + UGL + Efectores Sanitarios Propios, con comparativas públicas), y 22 municipios del Gran Buenos Aires + interior bonaerense. Todavía no tiene: alertas, deduplicación entre fuentes, el conector autenticado a COMPR.AR/BAC para comparativas completas (ver sección "Comparativas" arriba — la infraestructura de credenciales ya está, falta el scraper en sí), ni el barrido del interior de Mendoza/Buenos Aires ni de las demás UGL/agencias de PAMI más allá de lo ya conectado.

## Avisos por fuente y PBAC local

- Cada corrida de `src.ingest` registra en la tabla `estado_fuentes` si cada fuente se pudo actualizar. Si fallo, el buscador muestra un aviso ambar al filtrar por esa fuente (con la ultima fecha correcta y el motivo).
- `python -m src.ingest --solo <paso>` / `--excluir <paso>` corre o saltea pasos puntuales (por ejemplo `pbac`, `muni_moron`).
- PBAC no responde a las IP de GitHub Actions, por eso el workflow lo excluye. Mientras tanto corre desde una PC con `scripts/ingesta_pbac_local.ps1` (tarea programada de Windows "Radar - Ingesta PBAC", diaria 07:00). Es una solucion temporal: hay que moverlo a un lugar que no dependa de ninguna PC.

## Alertas por mail

Al final de la ingesta diaria, `python -m src.alertas` manda **un solo mail** a
`ventas1@icomsalud.com.ar` con los procesos **nuevos y vigentes** que contienen
alguna palabra clave (en título/descripción/organismo, en el texto del proceso
o en un renglón). Cada proceso se avisa una sola vez (tabla `avisos_enviados`);
si el envío falla, se reintenta en la corrida siguiente.

- La primera corrida solo "siembra": marca lo que ya estaba cargado como visto
  y **no** envía mail (serían cientos de procesos viejos).
- Probar sin enviar ni marcar nada: `python -m src.alertas --probar`.
- Secretos del environment `radar` en GitHub (Settings > Environments > radar):
  - `SMTP_USUARIO`: cuenta que envía (de icomsalud.com.ar).
  - `SMTP_CLAVE`: **contraseña de aplicación** de esa cuenta (Cuenta de Google >
    Seguridad > Verificación en 2 pasos > Contraseñas de aplicaciones).
- Opcionales (variables de entorno): `ALERTA_DESTINO` (varios, separados por
  coma), `SMTP_SERVIDOR` (por defecto `smtp.gmail.com`), `SMTP_PUERTO` (587) y
  `APP_URL` para los links del mail.

## Participación en procesos (Oppen)

`python -m src.sync_oppen --api` lee las cotizaciones de IcomSalud (no borrador)
por la API REST de Oppen (aplicación `RADARLIC`, solo lectura del registro
`Quote`; docs en `https://icomsalud.oppen.io/genericapi/RADARLIC/docs/`) y las
vincula, por el campo Referencia, con los procesos del radar. Con eso,
Comparativas muestra solo los procesos en los que participamos y el estado de
nuestra cotización.

- Secretos del environment `radar` en GitHub: `OPPEN_USUARIO` y `OPPEN_CLAVE`
  (usuario de Oppen con acceso a esa API). Sin ellos el paso se omite.
- Probar sin escribir en la base: `python -m src.sync_oppen --api --probar`
  (con `OPPEN_USUARIO` y `OPPEN_CLAVE` en el `.env` local).
- La API admite 60 pedidos por minuto; una carga completa usa unos 6.

## Órdenes de compra adjudicadas (lo ganado)

- **BAC**: `python -m src.cargar_bac_oc` lee las OC públicas (sin login) de los
  procesos en los que participamos (últimos 30 días del portal).
- **COMPR.AR**: `python -m src.cargar_oc_comprar_ar` entra a "Mis documentos
  contractuales" con la cuenta de proveedor y carga cada OC nueva. Necesita la
  credencial guardada en Configuración y el secreto `SECRETS_ENCRYPTION_KEY`
  (el mismo de la app) en el environment `radar`; sin él se omite.
- Ambas guardan total y detalle por renglón (`ordenes_compra`, `oc_renglones`),
  visibles en la ficha del proceso. Se marca "somos nosotros" por CUIT
  (`MIS_CUITS`, por defecto el de SEDESA S.A.).
