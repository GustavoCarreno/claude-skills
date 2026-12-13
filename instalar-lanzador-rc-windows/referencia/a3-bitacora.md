# A3 · La bitácora automática: bitacora.py, sus ganchos y bitacora.json

> Parte de la skill `instalar-lanzador-rc-windows`. El orden de todas las secciones y la tabla que dice
> en qué archivo vive cada una están en `SKILL.md`. Cuando aquí se cite otra sección (A3, B2b…),
> búscala en esa tabla.

## Contenido de este archivo

- A3. La bitácora automática
  - A3b. Los contactos que salen de cada sesión
  - A3c. Cuando pendientes.md se revisa y se deja igual
  - A3d. La bitácora va en docs/bitacora/, y el CLAUDE.md se queda corto

<!-- fin del encabezado agregado al partir -->

## A3. La bitácora automática


Al cerrar la sesión también atiende el `pendientes.md` del proyecto (A7), y puede crearlo si
de la sesión salió trabajo abierto. Un único archivo de Python, biblioteca estándar, **el
mismo que corre en Linux**.

> 📌 **El cierre también pone al día el calendario, y eso depende de A5.** La sesión que
> escribe la bitácora corre con una **lista cerrada** de herramientas, y las de Google
> Calendar vienen dentro. Si el cliente no conectó su calendario en A5, el cierre
> sencillamente no lo menciona y todo lo demás funciona igual. **Si está en Microsoft 365
> sus herramientas se llaman distinto y no están en la lista**, así que esa mitad se queda
> muda hasta que se extienda con la clave `herramientas` de abajo. Qué hace y qué nunca
> hace con el calendario está en A7.

```powershell
$hooks = "$env:USERPROFILE\.claude\hooks"
New-Item -ItemType Directory -Force -Path $hooks
Invoke-WebRequest -UseBasicParsing `
  -Uri "https://raw.githubusercontent.com/GustavoCarreno/claude-skills/main/bitacora/bitacora.py" `
  -OutFile "$hooks\bitacora.py"
```

> 💡 **Si ya clonaste el repo `claude-skills`** (en vez del one-liner de instalación, que
> lo clona a un temporal y lo borra), cópialo de ahí en su lugar:
> `Copy-Item <carpeta-del-clon>\bitacora\bitacora.py "$hooks\bitacora.py"`.

**Comprobar que llegó completo antes de seguir** — una descarga a medias es justo el
modo de fallar silencioso que este mecanismo no puede tener:

```powershell
(Get-Item "$hooks\bitacora.py").Length   # debe rondar los 58 KB (57.7 KB el 6 oct 2026), no 0
'' | python "$hooks\bitacora.py" pendiente
"código de salida: $LASTEXITCODE"
```

Si el tamaño sale en 0 o vacío, la descarga falló; si el `python` truena con una traza
en vez de terminar limpio, el archivo llegó corrupto o incompleto.

Configuración en `%USERPROFILE%\.claude\bitacora.json`:

```json
{ "raiz_proyectos": "C:/Users/<usuario>/claude", "umbral": 6, "max_recordatorios": 2 }
```

- **`raiz_proyectos`** con barras diagonales. Si apunta mal, el mecanismo **no dispara y no
  avisa**: su modo de fallar es el silencio.
- **`umbral`**: llamadas de herramienta antes de considerar que hay algo que registrar.
- **`instruccion`** (opcional): el texto que se le pide al asistente. **Para un cliente
  conviene reescribirlo en su vocabulario**; el de fábrica habla de "Session Log" y
  "pipeline", que no son palabras suyas.
- **`respaldo`**: `true` sube cada proyecto a su repositorio privado de GitHub al cerrar
  cada sesión. De fábrica viene apagado; se enciende en A9.
- **`herramientas`** (opcional): la lista cerrada con la que corre la sesión que escribe.
  De fábrica trae las de archivo más las de Google Calendar. **Se toca solo para un cliente
  en Microsoft 365**, agregando las suyas. Una lista mal escrita se ignora con aviso, en vez
  de dejar al mecanismo sin herramientas.

> ⚠️ **Un `instruccion` propio se queda sin el comando de A3c hasta que se le agregue.** El texto
> de fábrica trae en su punto de pendientes el comando `revisado` ya armado, con la ruta del
> Python y del proyecto. Un texto reescrito para el cliente lo pierde, y el cierre vuelve a
> pedir la bitácora cada vez que la sesión revisa `pendientes.md` y lo deja igual. **Se arregla
> agregando `{revisado}` dentro del punto de pendientes**, en un renglón como este:
> *"Si lo revisaste y queda igual porque esta sesión movió cero de él, corre {revisado} para
> dejar constancia."* El mecanismo lo sustituye por el comando al escribir la instrucción, y
> un texto que lo omite sigue funcionando, con la alarma de antes.

> 📌 **Cómo se averiguan los nombres si el cliente está en Microsoft 365, sin adivinarlos.**
> Los nombres reales dependen de cómo se llame su conector, así que se leen de su propia
> máquina: abrir una sesión ahí y pedirle **"dame los nombres exactos de las herramientas de
> calendario que tienes disponibles"**. Contesta con la lista completa, que sigue el patrón
> `mcp__claude_ai_<Conector>__<herramienta>`. Se copian a `herramientas` **junto con las seis
> de archivo** (`Read`, `Write`, `Edit`, `Bash`, `Glob`, `Grep`), porque la clave reemplaza la
> lista entera, no la extiende.
>
> ⚠️ **Dejar fuera la de borrar y la de contestar invitaciones**, igual que en la lista de
> fábrica. Es lo que vuelve esas dos cosas imposibles en vez de solo prohibidas, y es la
> garantía que se le ofrece al cliente en A7.

Los cuatro hooks van en `%USERPROFILE%\.claude\settings.json`, dentro de `"hooks"`,
sustituyendo `<python>` y `<usuario>`:

```json
{
  "hooks": {
    "PostToolUse": [{ "matcher": "Write|Edit|NotebookEdit|Bash",
      "hooks": [{ "type": "command", "command": "\"<python>\" \"C:\\Users\\<usuario>\\.claude\\hooks\\bitacora.py\" marcar" }] }],
    "Stop": [{ "hooks": [{ "type": "command", "command": "\"<python>\" \"C:\\Users\\<usuario>\\.claude\\hooks\\bitacora.py\" verificar" }] }],
    "SessionEnd": [{ "hooks": [{ "type": "command", "command": "\"<python>\" \"C:\\Users\\<usuario>\\.claude\\hooks\\bitacora.py\" cerrar" }] }],
    "SessionStart": [{ "hooks": [{ "type": "command", "command": "\"<python>\" \"C:\\Users\\<usuario>\\.claude\\hooks\\bitacora.py\" pendiente" }] }]
  }
}
```

> ⚠️ **Si `settings.json` ya existe, fusionar, no sobrescribir.** El primer arranque del paso
> 1b ya escribió cosas ahí.

### A3b. Los contactos que salen de cada sesión

Al cerrar, la bitácora revisa también si en la sesión apareció una persona con un dato para
localizarla (correo o teléfono), o un dato nuevo de alguien ya conocido (empresa, puesto, otro
teléfono). Con eso hace una de dos cosas:

| En la máquina | Qué pasa |
|---|---|
| Hay `gws` funcionando, que es el caso raro | Busca a la persona en Google Contacts, la crea si falta y le agrega solo los datos nuevos |
| Lo normal en un cliente | Escribe los contactos en `salida/contactos-AAAA-MM-DD.vcf` dentro del proyecto, agregando al final si ese archivo ya existe |

**Cero pasos de instalación:** viene dentro de `bitacora.py` desde el 5 de octubre de 2026.
Lo que sí toca es enseñarle al cliente a importar el archivo, que es un minuto en la
computadora:

1. Abrir `contacts.google.com`.
2. En el menú de la izquierda, **Importar**, escoger el `.vcf` y aceptar.
3. Revisar **Combinar y corregir**, donde Google junta los que ya existían.

> 📌 **Por qué un archivo y no directo a sus contactos.** Escribir en Google Contacts desde una
> sesión exige un cliente de Google Cloud por cuenta, que es justo la barrera que esta guía
> evita desde A5. Composio lo pide igual (medido el 5 de octubre de 2026), y los conectores de
> claude.ai cubren correo, calendario y Drive, sin contactos.

> ⚠️ **El archivo se queda fuera del repositorio**, porque `salida/` está en el gitignore de
> A6, y es lo correcto: trae datos de terceros. Y el lanzador sirve desde `salida/` solo
> audio, así que el `.vcf` se importa desde la computadora y no desde el teléfono.

Comprobar que el `bitacora.py` instalado ya lo trae (una copia vieja da `0`):

```powershell
@(Select-String -Path "$env:USERPROFILE\.claude\hooks\bitacora.py" -Pattern "contactos-").Count
```

### A3c. Cuando `pendientes.md` se revisa y se deja igual

Al cerrar, el mecanismo pide dos cosas escritas: el `CLAUDE.md` y el `pendientes.md`. Hasta
el 6 de octubre de 2026, **un `pendientes.md` revisado y dejado igual a propósito se leía como
sin atender**, y eso producía dos avisos falsos: el cierre pedía la bitácora ya escrita, y la
sesión siguiente avisaba de "sesiones que murieron sin registrar" que sí habían registrado.

Desde esa fecha `bitacora.py` trae tres cosas, y llegan solas al bajar el archivo de A3:

- **El comando `revisado`**, que deja constancia de que el archivo se revisó y queda igual
  con razón. Lo corre la sesión cuando lo necesita, porque la instrucción de fábrica se lo
  pide en su punto de pendientes, con la ruta del Python y del proyecto ya armadas.
- **Una marca de cierre terminado**, que el aviso de arranque respeta mientras haya cero
  trabajo posterior.
- **El aviso de cierre dice cuál de los dos archivos falta.**

**Comprobarlo**, con un proyecto cualquiera de la raíz:

```powershell
python "$env:USERPROFILE\.claude\hooks\bitacora.py" revisado "$env:USERPROFILE\claude\<proyecto>"
```

Esperado: `pendientes.md de <proyecto> quedo como revisado`. **Si termina sin imprimir
algo**, la ruta queda fuera de `raiz_proyectos` o el `bitacora.py` instalado es anterior al 6
de octubre de 2026.

> 📌 **En una máquina ya instalada basta volver a bajar `bitacora.py`** con el
> `Invoke-WebRequest` de A3. Cada máquina se queda con la versión del día en que se instaló,
> así que este paso es el que le lleva la corrección. Los ganchos y `bitacora.json` se quedan
> como estaban.

> ⚠️ **Sin medir en Windows todavía:** que el comando que la instrucción arma, con la ruta de
> `python.exe` entre comillas y contrabarras, corra tal cual desde la terminal de Claude Code.
> Al instalar, abrir una sesión, pedirle que corra el comando de su punto de pendientes, y ver
> el renglón de arriba.

### A3d. La bitácora va en `docs/bitacora/`, y el `CLAUDE.md` se queda corto

**La meta:** que el `CLAUDE.md` de cada proyecto diga cómo se trabaja hoy y quepa holgado, y que el
relato de cada sesión quede aparte, completo. El `CLAUDE.md` se carga entero en cada sesión, y
Claude Code avisa al arrancar «CLAUDE.md is over the 150.0k-char limit» cuando pasa de 150 mil
caracteres. Hasta el 11 de diciembre de 2026 cada cierre le agregaba su entrada y nada la sacaba:
en la máquina de Gustavo ocho proyectos pasaron del límite, uno con 665 mil caracteres. En la
máquina de un cliente pasa igual a los pocos meses.

Desde el 12 de diciembre de 2026, `bitacora.py`:

- **pide escribir la entrada de cada sesión en `docs/bitacora/AAAA-MM.md`** del proyecto, un archivo
  por mes y lo más nuevo arriba, y tocar el `CLAUDE.md` solo para lo que cambia de cómo se opera;
- **cuenta como bitácora escrita el `CLAUDE.md` o cualquier `.md` de `docs/bitacora/`**, así que un
  proyecto que todavía escribe en su `CLAUDE.md` sigue funcionando;
- **trae el comodín `{bitacora}`** para un `instruccion` propio en `bitacora.json` (ver arriba): ahí
  va la ruta del archivo del mes. Una plantilla vieja sin él sigue sirviendo, y seguirá escribiendo en
  el `CLAUDE.md` hasta que se le agregue.

**En una máquina ya instalada** basta volver a bajar `bitacora.py` con el comando de A3. Comprobar que es la
versión nueva (una copia vieja da `0`):

```powershell
Select-String -Path "$HOME\.claude\hooks\bitacora.py" -Pattern "docs/bitacora" | Measure-Object | Select-Object -ExpandProperty Count
```

**Sin medir en Windows todavía**: el cambio se probó en Linux el 12 de diciembre de 2026 (claude-skills `a4443eb`). Al instalar, cerrar una sesión con trabajo y ver que aparece `docs\bitacora\AAAA-MM.md` en el proyecto.

> 📌 **Un `CLAUDE.md` que ya creció se adelgaza una vez, con respaldo.** Antes de tocarlo: una marca de
> git (`git tag antes-de-adelgazar-AAAAMMDD`) y una copia comprimida fuera del proyecto. El relato se
> mueve tal cual a `docs/bitacora/` con una cabecera que diga de dónde salió, y en el `CLAUDE.md` se
> quedan las reglas vigentes con su porqué, lo que muerde y lo que está en curso. Después, un guion
> comprueba que cada renglón del original quedó en uno de los dos archivos, y se abre una sesión
> nueva para ver que el aviso de tamaño desapareció (renglón de verificación de A3d).
