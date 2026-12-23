# Generador de Etiquetas — Gran Almacén

Aplicación de escritorio (PyQt6) para generar e imprimir etiquetas de ubicación
de **51,20 × 25,00 mm (EVA58)** desde datos manuales, por serie, desde Excel o
desde las recepciones de **Odoo 18**.

La versión actual es la **4.1.2** y mantiene el mismo ejecutable, la misma
configuración y el flujo de actualización por GitHub Releases de versiones
anteriores.

## Arquitectura

El proyecto pasó de un único archivo (`ETIQUETAS GA.PY`) a una estructura
modular por capas. La regla de dependencias es:

```
ui  ──►  services  ──►  core
 │                         ▲
 └────────►  constants  ────┘
```

- **`core`** no conoce PyQt, Excel ni impresión: contiene modelos y reglas de
  negocio puras y testeables.
- **`services`** encapsula las integraciones externas (ReportLab, openpyxl,
  Windows, GitHub).
- **`ui`** contiene solo presentación y cableado de eventos.
- **`app.py`** compone las capas y arranca Qt.

### Estructura

```
SW-ETIQUETAS-GA/
├── ETIQUETAS GA.PY              # Lanzador compatible (entrypoint de PyInstaller)
├── etiquetas_ga/
│   ├── __init__.py              # Versión del paquete
│   ├── __main__.py              # python -m etiquetas_ga
│   ├── app.py                   # Arranque de QApplication
│   ├── config.py                # config.json, defaults y rutas de recursos
│   ├── constants.py             # Dimensiones, versión, repo y fuentes PDF
│   ├── core/
│   │   ├── models.py            # Etiqueta (dataclass)
│   │   ├── series.py            # Generación de códigos de serie
│   │   └── version.py           # Comparación de versiones
│   ├── services/
│   │   ├── excel.py             # Lectura y mapeo de columnas
│   │   ├── odoo.py              # Recepciones y ubicaciones desde Odoo
│   │   ├── pdf.py               # Generación del PDF (ReportLab)
│   │   ├── printing.py          # Impresoras y apertura de PDFs
│   │   ├── secure_store.py      # Cifrado DPAPI de credenciales
│   │   └── updates.py           # Consulta de releases en GitHub
│   └── ui/
│       ├── main_window.py       # Ventana principal
│       ├── odoo_dialog.py       # Diálogo de credenciales de Odoo
│       ├── preview.py           # Vista previa de la etiqueta
│       ├── splash.py            # Carga con logo y anillo animado
│       ├── theme.py             # Hoja de estilos Qt
│       └── workers.py           # Hilos de actualización/descarga/Odoo
├── tests/                       # Pruebas con pytest
├── requirements.txt             # Dependencias de ejecución
├── requirements-dev.txt         # Dependencias de desarrollo
├── pytest.ini
├── icono.ico
├── config.json
└── *.spec                       # Empaquetado con PyInstaller
```

### Responsabilidades por módulo

| Módulo | Responsabilidad |
| --- | --- |
| `core/models.py` | Modelo `Etiqueta`, normalización y expansión por cantidad. |
| `core/series.py` | Cálculo de rangos `prefijo.n2.n3.n4`. |
| `core/version.py` | Comparación segura de versiones (`v3.1.3`). |
| `services/pdf.py` | Composición y centrado de los bloques en el PDF. |
| `services/excel.py` | Cabeceras, autodetección de columnas y extracción de filas. |
| `services/odoo.py` | Cliente XML-RPC/JSON-RPC, recepciones y líneas con ubicación. |
| `services/printing.py` | Listado de impresoras, impresión y apertura del PDF. |
| `services/secure_store.py` | Cifrado/descifrado de credenciales con DPAPI. |
| `services/updates.py` | Consulta HTTP a la API de releases de GitHub. |
| `ui/main_window.py` | Formularios, acciones y persistencia de la UI. |
| `ui/odoo_dialog.py` | Configuración y prueba de conexión con Odoo. |
| `ui/preview.py` | Dibujo aproximado de la etiqueta. |
| `ui/splash.py` | Pantalla de carga con `carga.png` recortado y anillo circular animado. |
| `ui/workers.py` | Trabajo de red fuera del hilo de la interfaz. |
| `config.py` | Carga/guardado de `config.json` y rutas empaquetadas. |

## Ejecución

Requiere **Python 3.10 o superior**.

```powershell
pip install -r requirements.txt

# Opción 1: lanzador histórico (también usado por PyInstaller)
python "ETIQUETAS GA.PY"

# Opción 2
python -m etiquetas_ga
```

Al iniciar aparece una **pantalla de carga** con el logo `carga.png` en el
centro, recortado a su contenido y rodeado por un anillo que gira continuamente.
Se mantiene visible al menos ~0,7 s mientras se construye la ventana principal y
luego se cierra automáticamente.

## Secciones visibles

El menú **Ver** permite ocultar y volver a mostrar dos secciones de la ventana:

| Acción | Atajo | Oculta |
| --- | --- | --- |
| Vista previa | `Ctrl+1` | Panel derecho completo con la vista previa |
| Opciones de impresión | `Ctrl+2` | Fuente, tamaños, copias, impresora y casillas |
| Mostrar todo | `Ctrl+0` | Restaura ambas secciones |

Los modos de entrada y sus paneles permanecen siempre visibles. Las secciones
ocultas se guardan en `config.json` (`mostrar_vista_previa`,
`mostrar_opciones`) y se recuerdan al abrir la aplicación. Los botones de
generar PDF e imprimir siguen visibles aunque se oculten las opciones.

## Impresión

El selector **🖨 Impresora** (dentro de *Opciones e Impresión*, `Ctrl+2`)
muestra las impresoras instaladas en Windows, tanto locales como de red:

- La primera opción usa la **impresora predeterminada** del sistema.
- El resto de la lista permite elegir una impresora concreta.
- El botón **↻** vuelve a consultar la lista (por ejemplo, tras conectar una
  impresora nueva).
- La selección se guarda en `config.json` (`impresora`) y se restaura al
  abrir la aplicación.

La impresión se realiza directamente por la API de Windows (GDI), sin abrir el
visor de PDF ni el diálogo de impresión: el PDF se renderiza y cada página se
envía al driver de la impresora elegida, conservando el tamaño físico de la
etiqueta (51,20 × 25,00 mm) y centrándola en el área imprimible. Si GDI no está
disponible, se intenta SumatraPDF y, como último recurso, el verbo `printto`
del visor predeterminado. La enumeración de impresoras usa `winspool.drv`, por
lo que funciona en Windows 11 aunque `wmic` ya no esté instalado.

## Modo Odoo

El modo **Odoo** permite imprimir etiquetas de producto con su ubicación de
destino a partir de las recepciones del servidor (probado con **Odoo 18**).

1. Pulsa **⚙ Configurar** en la barra superior, junto al menú **Ver**, e
   indica:
   - **URL** del servidor (por ejemplo `https://miempresa.odoo.com`).
   - **Base de datos**.
   - **Usuario** y **contraseña o API key**.
2. Usa **Probar conexión** para validar las credenciales antes de guardar.
3. Para localizar una recepción por el **número de factura del proveedor**,
   escríbelo en la barra de búsqueda y pulsa **🔎 Buscar** (o `Enter`). Mientras
   se consulta Odoo aparece una **pantalla de carga** con el icono en el centro y
   un anillo circular girando a su alrededor. Puedes poner varios números
   separados por coma o espacio. La búsqueda revisa:
   - los campos de la propia recepción (`name`, `origin`, proveedor y campos
     personalizados con `invoice`/`factura`/`bill` en el nombre),
   - las **facturas de proveedor** (`account.move.ref`, `name`,
     `invoice_origin`) y las enlaza con la recepción a través de las facturas
     del pedido (`purchase.order.invoice_ids`) y de las líneas de pedido de
     compra,
   - el **pedido de compra** (`purchase.order.partner_ref`, `name`, `origin`) y
     sus recepciones,
   - el enlace directo de la recepción con su pedido
     (`stock.picking.purchase_id.partner_ref`).
4. Si la búsqueda encuentra una recepción, se carga automáticamente y su número
   aparece **debajo de la vista previa**, en azul y negritas. Si hay varias, se
   muestra la primera y el resto se indica en la barra de estado.
5. Revisa la tabla de líneas: muestra producto, código, ubicación destino y
   cantidad recibida. Por defecto se generan tantas etiquetas como unidades
   llegadas; puedes **cambiar el número** o **desmarcar** una línea para
   omitirla.

No hay filtro por estado ni selector manual de recepción: la búsqueda por
factura es la única entrada.

Notas de seguridad y comportamiento:

- La contraseña/API key se cifra con **Windows DPAPI** antes de guardarse en
  `config.json`. Solo el usuario de Windows actual puede descifrarla. Si
  desactivas la casilla de guardado, la contraseña solo vive en memoria durante
  la sesión.
- El cliente usa **XML-RPC** (compatible con Odoo 18 y API keys) y recurre a
  **JSON-RPC** de sesión si el servidor tiene XML-RPC deshabilitado.
- Las llamadas a Odoo se ejecutan en un **hilo aparte** para no bloquear la
  interfaz.
- Si una línea tiene cantidad recibida `0`, no genera etiquetas por defecto,
  pero puedes activarla manualmente.

## Pruebas

```powershell
pip install -r requirements-dev.txt
pytest
```

Las pruebas cubren modelos, series, configuración, comparación de versiones,
lectura de Excel, generación de PDF, cifrado de credenciales, mapeo de datos de
Odoo (sin conexión real, mediante un cliente falso) y la selección/impresión de
impresoras (con las APIs de Windows simuladas).

## Compilación

Se conserva el nombre del ejecutable y los `.spec` existentes:

```powershell
pyinstaller "ETIQUETAS GA.spec"
```

El resultado es `dist/ETIQUETAS GA.exe`. El `.spec` incluye los submódulos de
códigos de barra de ReportLab, el icono y el logo de carga `carga.png`.
`Generador Etiquetas Gran Almacen.spec` se mantiene como alternativa heredada.

## Compatibilidad conservada

- **Ejecutable**: mismo nombre y mismo entrypoint (`ETIQUETAS GA.PY`).
- **Configuración**: `config.json` se lee/escribe junto al `.exe` en modo
  compilado y en la raíz del proyecto en desarrollo. Las claves existentes no
  cambian; los valores faltantes (incluidos los de `serie`) se completan con los
  defaults.
- **Versión**: se define en `etiquetas_ga/constants.py` (`VERSION`).
- **Actualizaciones**: se consulta la última release de
  `Lacho101/SW-ETIQUETAS-GA`, se descarga el asset `.exe` y se reemplaza el
  ejecutable actual mediante el mismo script de Windows.

## Flujo de actualización

1. Actualizar `VERSION` en `etiquetas_ga/constants.py` **en el mismo commit** del
   tag. Si se publica el tag sin este cambio, el `.exe` se reconoce como la
   versión anterior y el aviso aparece en bucle.
2. Compilar con `pyinstaller "ETIQUETAS GA.spec"` y publicar el tag `vX.Y.Z`
   adjuntando `dist/ETIQUETAS GA.exe` como asset de la release.
3. La app compara versiones al iniciar (o desde “Buscar ahora”) y muestra el
   botón **Actualizar** cuando hay una versión superior.
4. Al aceptar, descarga el `.exe`, verifica tamaño y cabecera `MZ`, prepara
   `_actualizar.bat` (con respaldo `.bak`), cierra la app y relanza la nueva
   versión.
5. El estado de la última release se guarda en `_estado_actualizacion.json`
   junto a `config.json`. Una release ya aplicada u omitida no vuelve a avisar;
   el botón **Omitir esta versión** permite hacerlo explícitamente. Si se
   reemplaza el asset de una release con el mismo tag, GitHub le da un id nuevo
   y la app vuelve a avisar.

## Notas de diseño

- `Etiqueta` es una `dataclass` inmutable en la práctica y sustituye el uso de
  diccionarios sueltos entre UI, Excel, PDF y Odoo. Incluye `ubicacion` para
  las etiquetas de recepción.
- La UI no genera PDFs, no lee Excel ni habla con Odoo directamente: solo llama
  a servicios.
- `config.py` usa `copy.deepcopy` y combina recursivamente las secciones
  anidadas (`serie`, `odoo`), evitando que una configuración antigua comparta o
  pierda valores por defecto.
- Los errores de red y disco se manejan sin bloquear la interfaz (workers e
  `try/except` en servicios).
