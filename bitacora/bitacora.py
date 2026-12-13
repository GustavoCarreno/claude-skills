#!/usr/bin/env python3
"""Bitacora automatica de cada proyecto (docs/bitacora/AAAA-MM.md). Un solo archivo, Linux y Windows.

Resuelve los cuatro puntos que bloqueaban impartir esto a un cliente:

1. **La ruta raiz ya no esta clavada.** Se configura, y si no hay configuracion
   se deduce. Importa porque el modo de fallar de este mecanismo es salir en
   silencio: con la raiz equivocada nunca dispara y nadie se entera.
2. **Corre igual en Windows**, que era el bloqueo del stack de Sergio.
3. **Sin `jq`.** Era una instalacion extra que en una laptop corporativa pasa por
   un departamento de Sistemas ajeno.
4. **El texto de la instruccion es configurable**, porque el original esta
   redactado en el vocabulario de Gustavo (Session Log, pipeline) y un ejecutivo
   necesita el suyo.

Subcomandos, uno por hook:

    bitacora.py marcar        PostToolUse   lleva la cuenta de trabajo sin registrar
    bitacora.py verificar     Stop          pide la bitacora antes de terminar
    bitacora.py cerrar        SessionEnd    la escribe al cerrar la sesion
    bitacora.py pendiente     SessionStart  recoge lo que quedo sin registrar
    bitacora.py cerrar --proyecto <ruta>    para el lanzador, que no sabe el id
    bitacora.py escribir <sid> <ruta>       interno: la sesion que escribe

Configuracion opcional en ~/.claude/bitacora.json:

    {"raiz_proyectos": "C:/Users/gusta/claude", "umbral": 6,
     "max_recordatorios": 2, "instruccion": "...", "herramientas": [...]}
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import shutil

# Se calculan en cada llamada, no al importar. Un valor congelado al importar
# haria imposible que las pruebas redirijan el estado, y ademas amarraria el
# script al HOME que tuviera el proceso en ese instante.
def _ruta_config():
    return Path.home() / ".claude" / "bitacora.json"


def _dir_marcas():
    return Path.home() / ".cache" / "claude-bitacora"


def _ruta_log():
    return _dir_marcas() / "cierres.log"

VENTANA_CIERRE = 120      # segundos en que un segundo disparo se toma por duplicado
RETENCION_DIAS = 3
TIEMPO_CIERRE = 600

# Lo que la sesion escritora puede tocar. Es una lista cerrada: lo que no
# aparece aqui queda bloqueado, porque en modo -p nadie puede conceder un
# permiso que se pida a media corrida.
#
# Las de calendario estan por el punto 6 de la instruccion. Se escogieron una
# por una: delete_event y respond_to_event NO estan a proposito, para que
# borrar un evento y contestar una invitacion sean imposibles y no solo esten
# prohibidos en la prosa. Lo que si depende de la prosa es no mover invitados
# y notificar con NONE, porque ambos son parametros de update_event y no
# herramientas aparte.
#
# Ojo si el cliente esta en Microsoft 365: sus herramientas se llaman distinto
# y no estan aqui, asi que el punto 6 se queda mudo. Se extiende con la clave
# "herramientas" de ~/.claude/bitacora.json.
HERRAMIENTAS_CIERRE = [
    "Read", "Write", "Edit", "Bash", "Glob", "Grep",
    "mcp__claude_ai_Google_Calendar__list_calendars",
    "mcp__claude_ai_Google_Calendar__list_events",
    "mcp__claude_ai_Google_Calendar__search_events",
    "mcp__claude_ai_Google_Calendar__get_event",
    "mcp__claude_ai_Google_Calendar__update_event",
    "mcp__claude_ai_Google_Calendar__create_event",
]

INSTRUCCION_POR_DEFECTO ="""Escribe la bitacora de la sesion en {bitacora}, sin que el usuario tenga que pedirlo:

1. Agrega la entrada de esta sesion ARRIBA de las demas en ese archivo (lo mas nuevo primero), o actualiza la de hoy si ya existe. Si el archivo no existe, crealo con el encabezado "# Bitacora, AAAA-MM" y la entrada debajo. La bitacora va ahi y no en {archivo}: el CLAUDE.md se carga completo en cada sesion, y Claude Code avisa cuando pasa de 150 mil caracteres.
2. Respeta el formato y el estilo de las entradas que ya existan en la carpeta de la bitacora. No reescribas lo viejo.
3. Registra lo que se decidio, lo que se entrego y lo que quedo pendiente, con quien depende cada pendiente.
4. En {archivo} toca solo lo que cambio de como se opera el proyecto hoy (una regla nueva, un dato que dejo de ser cierto, lo que esta en curso), en pocas lineas y sin relato.
5. Atiende tambien {pendientes}, la lista de pendientes del proyecto:
   - Si ese archivo YA EXISTE: palomea las tareas que esta sesion hizo y verifico, y tambien las del usuario de las que en la sesion quedo constancia de que ya se hicieron (te lo dijo con todas sus letras, o lo comprobaste por tu cuenta). ANTE LA DUDA NO PALOMEES: anota en la nota de la tarea lo que se supo y dejasela a el. Al palomear agrega " ✓ AAAA-MM-DD HH:MM" con hora local al final del texto de la tarea, y si fue por constancia di en la nota de donde salio. Agrega las tareas nuevas que salieron de esta sesion, en la seccion que corresponda segun quien deba mover, con sus indicadores. NO descartes, NO reordenes, y NUNCA borres un renglon [x] ni [-]: son un registro que el usuario creo con el dedo. Conserva el fin de linea y la marca de orden de bytes que el archivo ya traiga.
   - Si lo revisaste y queda igual porque esta sesion no movio nada de el, corre {revisado} para dejar constancia. Sin eso, un archivo quieto se lee como sin atender y el cierre lo sigue pidiendo.
   - Si NO EXISTE: crealo solo si de esta sesion salio trabajo abierto de verdad, con el formato de la convencion. Si el proyecto quedo quieto, no crees nada y no lo menciones.
6. Atiende tambien el calendario, porque es la otra mitad de la convencion: el calendario dice CUANDO y pendientes.md dice SI YA SE HIZO. Toca unicamente los bloques que esta sesion movio de verdad. Cual es suele estar citado en CLAUDE.md o en la nota del pendiente.
   - COMO ENCUENTRAS EL BLOQUE, en este orden: primero la cita en la nota del pendiente o en CLAUDE.md; si no hay cita, buscalo con search_events por el nombre del pendiente o del proyecto. ACTUA SOLO SI HAY UNA COINCIDENCIA CLARA. Con dos plausibles o con ninguna, no toques nada y dilo en una linea: equivocarse de bloque es peor que no hacer nada.
   - DEJA LA CITA ESCRITA en la nota del pendiente, con la fecha del bloque, cada vez que identifiques o agendes uno. Es lo que hace que la proxima sesion no tenga que adivinar, y lo que sostiene solo el enganche entre los dos archivos.
   - ACTUALIZA el bloque que ya existe cuando la sesion produjo material que se va a usar en el, cuando cambio de que trata, o cuando cambiaron sus supuestos. Pon al dia la descripcion AGREGANDO, sin reescribir ni borrar lo que ya decia, y cita ahi la ruta de lo que se genero en vez de adjuntarlo. Verifica leyendo el evento de vuelta: la respuesta de la escritura no es prueba de que quedo.
   - SIEMPRE con notificationLevel NONE, en toda escritura. De fabrica es ALL, o sea que actualizar un bloque que ya tiene invitados les manda correo a todos, sin que nadie lo haya pedido y desde una sesion que corre sola.
   - AGENDA un bloque nuevo solo si el usuario lo pidio en la sesion, o si un pendiente nuevo trae fecha ya comprometida con alguien mas. Un pendiente sin fecha vive en pendientes.md y no en el calendario.
   - NO AGREGUES NI QUITES INVITADOS. Mover asistentes manda correo y eso sale de la maquina. Se propone en una linea y lo decide el usuario.
   - NO BORRES eventos por iniciativa propia, aunque su pendiente ya se haya cerrado. Dilo en una linea al final y que el decida. La herramienta de borrar tampoco esta disponible aqui, a proposito.
   - Si no tienes herramientas de calendario, o no hubo nada que tocar, no lo menciones.
7. Atiende tambien los contactos. Si en la sesion aparecio una persona real con al menos un dato para localizarla (correo o telefono), o un dato nuevo de alguien ya conocido (correo, telefono, empresa, puesto), llevalo a los contactos de Google del usuario:
   - Copia tal cual lo que se dijo o se leyo en la sesion; lo que falte se queda vacio. Un nombre que salio de una transcripcion puede venir mal escrito: agregalo igual y dilo en su nota. Deja fuera al propio usuario y a las cuentas automaticas (no-reply, avisos de sistemas).
   - Si en esta maquina responde `gws people people searchContacts`, usalo. Antes de crear, busca por correo y por telefono. La busqueda tarda hasta un minuto en ver un contacto recien creado, asi que dentro de esta misma corrida recuerda los que ya creaste. Si existe, agrega SOLO los campos que falten con updateContact, con el etag que te dio get: actualizar un campo REEMPLAZA su lista entera, asi que manda lo que ya tenia mas lo nuevo. Si no existe, crealo con createContact.
   - CONSERVA todo dato que el contacto ya tenia y deja intactos los demas contactos: se agrega, y borrar o sobrescribir queda fuera de este punto. Si un dato choca con uno existente, ponlo junto al viejo.
   - En la nota (biographies) de cada contacto creado o tocado agrega un renglon "Agregado por la bitacora de <proyecto> el AAAA-MM-DD: <de donde salio>", al final de lo que ya decia.
   - gws imprime un renglon antes del JSON: lee la salida desde la primera llave y nunca la pases directo a jq, que da un error falso. Antes de repetir una escritura, verifica con get o con una busqueda si ya quedo.
   - Si gws esta ausente o falla, escribe los contactos como vCard en salida/contactos-AAAA-MM-DD.vcf dentro del proyecto, agregando al final si ya existe, para que el usuario los importe a Google cuando quiera.
   - Nombra en la entrada de la bitacora a quienes agregaste o actualizaste. Si la sesion trajo cero contactos, omite el tema.

Si de verdad no hubo nada que valga la pena registrar, dilo en una linea y termina sin escribir nada."""


# --------------------------------------------------------------------------
# Configuracion

def _ejecutable_claude():
    """Donde vive Claude Code.

    Los hooks NO heredan el PATH interactivo, ni en Linux ni en Windows: un hook
    que solo invoque "claude" falla con FileNotFoundError y, si nadie registra el
    error, el mecanismo entero queda inservible sin que se note. Es la misma
    familia del gotcha del PATH en las unidades de systemd.
    """
    hallado = shutil.which("claude")
    if hallado:
        return hallado
    candidatos = []
    if os.name == "nt":
        appdata = os.environ.get("APPDATA")
        if appdata:
            candidatos.append(Path(appdata) / "npm" / "claude.cmd")
        candidatos.append(Path.home() / "AppData" / "Roaming" / "npm" / "claude.cmd")
        candidatos.append(Path.home() / ".local" / "bin" / "claude.exe")
    else:
        candidatos.append(Path.home() / ".local" / "bin" / "claude")
        candidatos.append(Path("/usr/local/bin/claude"))
    for ruta in candidatos:
        if ruta.exists():
            return str(ruta)
    return "claude"      # ultimo recurso: que falle con un error visible


UMBRAL_POR_DEFECTO = 6
MAX_RECORDATORIOS_POR_DEFECTO = 2


def _avisar_una_vez(clave, mensaje):
    """Registra un problema de configuracion sin inundar cierres.log.

    Un typo en bitacora.json es persistente: sin este freno, cada invocacion
    de cada hook (potencialmente cientos al dia) escribiria la misma linea.
    El marcador vive junto a las demas marcas y lo barre la limpieza de tres
    dias, asi que el aviso puede volver a salir si el problema sigue vivo
    mucho tiempo despues, en vez de desaparecer para siempre tras la primera
    vez.
    """
    try:
        marcador = _dir_marcas() / f"aviso-{clave}"
        if marcador.exists():
            return
        _tocar(marcador)
    except OSError:
        pass
    _apuntar(mensaje)


def _entero_config(datos, clave, defecto):
    """int() tolerante: un valor invalido no puede tumbar todos los hooks.

    int("seis") revienta con ValueError. Sin este freno eso escapa de _config
    y mata marcar/verificar/cerrar/pendiente en cada llamada, para siempre,
    hasta que alguien note que el mecanismo dejo de escribir nada.
    """
    valor = datos.get(clave, defecto)
    try:
        return int(valor)
    except (TypeError, ValueError):
        _avisar_una_vez(
            f"config-{clave}",
            f"config invalida  {clave}={valor!r} no es un numero, se usa "
            f"el valor por defecto {defecto}",
        )
        return defecto


def _config():
    datos = {}
    try:
        with open(_ruta_config(), encoding="utf-8") as fh:
            cargado = json.load(fh)
        if isinstance(cargado, dict):
            datos = cargado
    except (OSError, json.JSONDecodeError):
        pass

    raiz = datos.get("raiz_proyectos")
    if not raiz:
        # Sin configuracion, la convencion del lanzador: <perfil>/claude.
        raiz = str(Path.home() / "claude")
    raiz_path = Path(raiz)
    if not raiz_path.exists():
        # El modo de fallar de este mecanismo es el silencio: con la raiz
        # mal apuntada, _proyecto_valido nunca es cierto para nadie y el
        # hook nunca dispara para ningun proyecto, sin ningun error visible.
        _avisar_una_vez(
            "raiz-proyectos",
            f"config invalida  raiz_proyectos={raiz!r} no existe en este "
            "equipo, el mecanismo no va a disparar para ningun proyecto "
            "hasta que se corrija",
        )
    return {
        "raiz": raiz_path,
        "claude_bin": datos.get("claude_bin") or _ejecutable_claude(),
        "umbral": _entero_config(datos, "umbral", UMBRAL_POR_DEFECTO),
        "max_recordatorios": _entero_config(
            datos, "max_recordatorios", MAX_RECORDATORIOS_POR_DEFECTO
        ),
        "instruccion": datos.get("instruccion") or INSTRUCCION_POR_DEFECTO,
        "herramientas": _lista_config(datos, "herramientas", HERRAMIENTAS_CIERRE),
        "respaldo": datos.get("respaldo") is True,
        "gh_bin": datos.get("gh_bin") or _ejecutable("gh", _CANDIDATOS_GH),
        "git_bin": datos.get("git_bin") or _ejecutable("git", _CANDIDATOS_GIT),
    }


def _lista_config(datos, clave, defecto):
    """Una lista de la configuracion, o la de fabrica si no sirve.

    Se valida en vez de confiar: una clave mal escrita (una cadena suelta,
    una lista con numeros) dejaria la sesion escritora sin sus herramientas
    de siempre, y este mecanismo no puede fallar en silencio.
    """
    valor = datos.get(clave)
    if isinstance(valor, list) and valor and all(
        isinstance(x, str) and x.strip() for x in valor
    ):
        return [x.strip() for x in valor]
    if valor is not None:
        _avisar_una_vez(
            f"config-{clave}",
            f"config invalida  {clave}={valor!r} no es una lista de textos, "
            "se usa la de fabrica",
        )
    return list(defecto)


# --------------------------------------------------------------------------
# Marcas

def _resolver(ruta):
    try:
        return Path(ruta).resolve()
    except (OSError, RuntimeError):
        return None


def _proyecto_valido(proy, raiz):
    """Del ecosistema configurado y con CLAUDE.md propio que mantener."""
    if proy is None:
        return False
    try:
        proy.relative_to(raiz.resolve())
    except (ValueError, OSError):
        return False
    return (proy / "CLAUDE.md").is_file()


def _canonizar(proy, raiz):
    """El checkout principal del repositorio de proy, cuando aplica.

    Un worktree que cuelga dentro del proyecto pasa por proyecto propio --
    esta bajo la raiz y tiene su CLAUDE.md -- asi que se ganaba su propio
    slug. Una misma sesion dejaba entonces DOS juegos de marcas, y las dos
    guardas de idempotencia del cierre (la de sesion y la de proyecto) se
    calculan sobre el slug, asi que ninguna veia a la otra: el cierre lanzaba
    dos escritores headless. Medido el 9 ago 2026 en cierres.log, lineas 98 y
    99, sid e1f5b363, los dos con rc=0.

    Canoniza SOLO la identidad, no el directorio de trabajo: el escritor
    headless sigue retomando la sesion en el arbol donde de verdad vivio,
    porque Claude Code guarda el historial por cwd y resumir desde otro lado
    no lo encuentra.

    Las dos guardas, y las dos tienen prueba: el principal tiene que seguir
    siendo un proyecto valido del ecosistema, o sea con CLAUDE.md y bajo la
    raiz. Sin ellas, un arbol prestado de un repositorio de fuera sacaria la
    identidad de la raiz y _slug reventaria con ValueError.
    """
    try:
        comun = _dir_git_comun(proy)
    except OSError:
        return proy
    # Solo cuando el comun se llama .git su padre es un checkout; un
    # repositorio pelon (foo.git) no tiene arbol de trabajo. Misma razon que
    # en _checkouts.
    if comun is None or comun.name != ".git":
        return proy
    principal = comun.parent
    if principal == proy or not _proyecto_valido(principal, raiz):
        return proy
    return principal


def _slug(proy, raiz):
    relativa = _canonizar(proy, raiz).relative_to(raiz.resolve())
    return "-".join(relativa.parts)


def _base(sid, proy, raiz):
    return _dir_marcas() / f"{sid}__{_slug(proy, raiz)}"


def _leer_entero(ruta):
    try:
        return int(ruta.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return 0


def _tocar(ruta):
    _dir_marcas().mkdir(parents=True, exist_ok=True)
    ruta.write_text("", encoding="utf-8")


def _mtime(ruta):
    try:
        return ruta.stat().st_mtime
    except OSError:
        return None


def _dir_git_comun(proy):
    """El .git compartido del repositorio de proy, o None si no hay.

    Sin invocar a git, a proposito: esto corre en cada llamada de herramienta
    y leer dos archivos chicos cuesta muchisimo menos que un subproceso. En un
    arbol de trabajo enlazado, .git es un ARCHIVO con "gitdir: <ruta>", y ese
    directorio administrativo trae un commondir que apunta al .git del
    checkout principal.
    """
    punto = proy / ".git"
    if punto.is_dir():
        return punto
    if not punto.is_file():
        return None
    texto = punto.read_text(encoding="utf-8", errors="replace").strip()
    if not texto.startswith("gitdir:"):
        return None
    admin = Path(texto.split(":", 1)[1].strip())
    if not admin.is_absolute():
        admin = proy / admin
    # Sin commondir, la convencion de git deja el .git comun dos niveles
    # arriba: <principal>/.git/worktrees/<nombre>.
    comun = admin / ".." / ".."
    archivo = admin / "commondir"
    if archivo.is_file():
        relativo = archivo.read_text(encoding="utf-8", errors="replace").strip()
        if relativo:
            comun = admin / relativo
    comun = comun.resolve()
    return comun if comun.is_dir() else None


def _checkouts(proy):
    """proy y los demas arboles de trabajo del MISMO repositorio.

    Un worktree de git no es otro proyecto: es el mismo, en otra rama. La
    bitacora que una sesion escribe ahi cuenta igual que la del checkout
    principal.

    Sin esto, el vigilante acierta en la senal y se equivoca en la conclusion.
    Medido el 9 ago 2026 en el proyecto lanzador: una sesion trabajo en
    .claude/worktrees/retroalimentacion-por-pendiente, escribio ahi su
    bitacora y la confirmo en la rama; el SessionStart siguiente, ya en el
    checkout principal, la reporto como muerta sin registrar. Con subagentes
    en worktrees eso se repite cada vez.
    """
    arboles = [proy]
    try:
        comun = _dir_git_comun(proy)
        if comun is None:
            return arboles
        # Solo cuando el comun se llama .git su padre es un checkout. Un
        # repositorio pelon (foo.git) no tiene arbol de trabajo, y su padre es
        # un directorio ajeno que no hay que mirar.
        if comun.name == ".git":
            arboles.append(comun.parent)
        for gitdir in sorted((comun / "worktrees").glob("*/gitdir")):
            texto = gitdir.read_text(encoding="utf-8", errors="replace").strip()
            if texto:
                arboles.append(Path(texto).parent)
    except OSError:
        pass

    vistos, unicos = set(), []
    for ruta in arboles:
        try:
            clave = ruta.resolve()
        except (OSError, RuntimeError):
            continue
        if clave in vistos or not clave.is_dir():
            continue
        vistos.add(clave)
        unicos.append(clave)
    return unicos


def _ruta_bitacora(proy, hoy=None):
    """La bitacora del mes: docs/bitacora/AAAA-MM.md dentro del proyecto.

    Desde el 12 dic 2026 la entrada de cada sesion va ahi y no al CLAUDE.md,
    que se carga completo en cada sesion y llego a 579 KB en lanzador.
    """
    import datetime
    hoy = hoy or datetime.date.today()
    return proy / "docs" / "bitacora" / f"{hoy:%Y-%m}.md"


def _bitacora_escrita(arboles):
    """El mtime mas nuevo entre el CLAUDE.md y los .md de docs/bitacora.

    Cuenta cualquier archivo de esa carpeta, no solo el del mes: un proyecto
    puede llevar un nombre propio (lanzador usa 2026-ago-dic-lanzador.md), y
    una sesion que cruza la medianoche de fin de mes escribe en el anterior.
    El CLAUDE.md sigue contando para los proyectos que aun no se mudan.
    """
    fechas = []
    for arbol in arboles:
        fechas.append(_mtime(arbol / "CLAUDE.md"))
        carpeta = arbol / "docs" / "bitacora"
        if carpeta.is_dir():
            fechas.extend(_mtime(f) for f in carpeta.glob("*.md"))
    fechas = [f for f in fechas if f is not None]
    return max(fechas) if fechas else None


def _mtime_reciente(nombre, arboles):
    """El mtime mas nuevo de <nombre> entre los checkouts del repositorio."""
    fechas = [f for f in (_mtime(arbol / nombre) for arbol in arboles)
              if f is not None]
    return max(fechas) if fechas else None


def _marca_revisado(proy, raiz):
    """Marca de PROYECTO: pendientes.md se reviso y se dejo igual a proposito.

    Nace del 6 oct 2026 en leanergy, y antes del 21, 27 y 28 sep: una sesion
    cuyo trabajo era de otro proyecto escribia y confirmaba su bitacora, dejaba
    pendientes.md intacto con razon, y el cierre la seguia pidiendo, porque un
    archivo quieto se leia siempre como "sin atender". La marca la deja el
    subcomando revisado, y cuenta como si pendientes.md se hubiera escrito a
    esa hora. Es por proyecto y no por sesion porque lo revisado es el archivo.
    """
    return _dir_marcas() / f"pendientes-revisado__{_slug(proy, raiz)}"


def _pendientes_atendido(proy, arboles):
    """La hora mas nueva en que pendientes.md se escribio o se dio por revisado.

    None si el archivo no existe: donde no hay lista no hay nada que atender,
    y una marca de revisado sola no la inventa.
    """
    escrito = _mtime_reciente("pendientes.md", arboles)
    if escrito is None:
        return None
    try:
        revisado = _mtime(_marca_revisado(proy, _config()["raiz"]))
    except (ValueError, OSError):
        revisado = None
    return max(escrito, revisado) if revisado is not None else escrito


def _sin_atender(proy, trabajo):
    """Los archivos del cierre que quedaron mas viejos que el trabajo.

    El CLAUDE.md cuenta siempre; si no existe, todo el trabajo esta sin
    registrar. El pendientes.md cuenta SOLO SI EXISTE: donde no hay lista no
    hay nada que atender, y el punto 5 de la instruccion ya decide por su
    cuenta si vale la pena crearla.

    Se mira en todos los arboles de trabajo del repositorio, no solo en el
    directorio de proy: ver _checkouts.
    """
    arboles = _checkouts(proy)
    escrito = _bitacora_escrita(arboles)
    if escrito is None or trabajo > escrito:
        return True
    pendientes = _pendientes_atendido(proy, arboles)
    return pendientes is not None and trabajo > pendientes


def _que_falta(proy, trabajo):
    """Cual de los dos archivos del cierre quedo mas viejo que el trabajo."""
    arboles = _checkouts(proy)
    falta = []
    escrito = _bitacora_escrita(arboles)
    if escrito is None or trabajo > escrito:
        falta.append("bitacora")
    pendientes = _pendientes_atendido(proy, arboles)
    if pendientes is not None and trabajo > pendientes:
        falta.append("pendientes.md")
    return falta


def _acaba_de_atender(proy, trabajo):
    """Esta llamada dejo mas nuevo alguno de los dos archivos del cierre.

    Se mide por mtime y no por el file_path del payload, que es la trampa ya
    conocida: una bitacora escrita con un heredoc o con sed no pasa por Write
    ni por Edit y quedaria contada al reves.
    """
    arboles = _checkouts(proy)
    for cuando in (_bitacora_escrita(arboles),
                   _pendientes_atendido(proy, arboles)):
        if cuando is not None and cuando > trabajo:
            return True
    return False


def _hay_pendiente(base, proy, umbral):
    """Hubo trabajo real que todavia no se registro.

    Se compara contra el mtime real de los archivos, no contra una marca que
    escriba el hook. Antes se marcaba solo cuando la escritura pasaba por Write
    o Edit, asi que escribir la bitacora con un heredoc o con sed la contaba
    como trabajo, o sea al reves. Observado cuatro veces entre julio y agosto
    de 2026.

    Mira los DOS archivos del cierre, no solo el CLAUDE.md. Medido el 9 ago
    2026: una sesion escribio su bitacora a media faena, el conteo se reinicio
    por eso, cerro con 2 llamadas de 6 y el punto 5 de la instruccion -- el que
    atiende pendientes.md -- no corrio nunca. El efecto era perverso: mientras
    mas disciplinada la sesion con su bitacora, mas segura de no tocar nunca
    los pendientes, y dos tareas ya hechas siguieron pintandose como abiertas
    en el telefono.
    """
    if _leer_entero(Path(str(base) + ".conteo")) < umbral:
        return False
    trabajo = _mtime(Path(str(base) + ".trabajo"))
    if trabajo is None:
        return False
    # Un escritor de cierre que termino con rc=0 despues del ultimo trabajo ya
    # registro esta sesion, aunque haya dejado pendientes.md igual con razon.
    # Sin esto pendiente() la daba por muerta sin registrar en la sesion
    # siguiente. Medido el 6 oct 2026 en leanergy, sesion ead758bc.
    hecho = _mtime(Path(str(base) + ".cierre-hecho"))
    if hecho is not None and hecho >= trabajo:
        return False
    return _sin_atender(proy, trabajo)


def _comando_revisado(proy):
    return f'"{sys.executable}" "{Path(__file__).resolve()}" revisado "{proy}"'


def _instruccion(cfg, proy):
    """La instruccion del cierre ya llenada. Una plantilla propia en
    bitacora.json puede omitir {revisado}: format ignora lo que sobra."""
    return cfg["instruccion"].format(
        archivo=proy / "CLAUDE.md", pendientes=proy / "pendientes.md",
        bitacora=_ruta_bitacora(proy),
        revisado=_comando_revisado(proy),
    )


def _payload():
    try:
        crudo = sys.stdin.read()
    except Exception:
        return {}
    try:
        datos = json.loads(crudo)
    except (json.JSONDecodeError, TypeError):
        return {}
    return datos if isinstance(datos, dict) else {}


def _contexto(datos, cfg):
    """(session_id, ruta del proyecto) o (None, None) si no aplica."""
    sid = datos.get("session_id")
    bruto = datos.get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    proy = _resolver(bruto)
    if not sid or not _proyecto_valido(proy, cfg["raiz"]):
        return None, None
    return sid, proy


# --------------------------------------------------------------------------
# Subcomandos

def marcar():
    cfg = _config()
    datos = _payload()
    sid, proy = _contexto(datos, cfg)
    if not sid:
        return 0

    base = _base(sid, proy, cfg["raiz"])

    # Causa B del defecto de marcas. Si el CLAUDE.md quedo mas nuevo que el
    # ultimo trabajo, la bitacora ya se escribio y esta herramienta es parte de
    # la verificacion que sigue. Contarla rearma la alarma que se acaba de
    # apagar, y reescribir la bitacora para callarla la vuelve a disparar: es
    # un bucle, no un aviso suelto. Medido el 3 ago 2026 a las 00:45.
    #
    # Se toca .trabajo ademas de poner el conteo en cero. Sin eso, el CLAUDE.md
    # quedaria mas nuevo para siempre y el trabajo real posterior no volveria a
    # contarse nunca.
    #
    # La alarma se apaga solo cuando los DOS archivos del cierre quedaron al
    # dia. Antes bastaba el CLAUDE.md, asi que escribir la bitacora a media
    # faena reiniciaba el conteo y dejaba pendientes.md sin atender hasta el
    # cierre, que ya nunca se disparaba. Bajar el umbral no lo arreglaba: el
    # problema no era su altura, era que un archivo apagaba la alarma del otro.
    trabajo = Path(str(base) + ".trabajo")
    marca_trabajo = _mtime(trabajo)
    if marca_trabajo is not None and not _sin_atender(proy, marca_trabajo):
        _dir_marcas().mkdir(parents=True, exist_ok=True)
        Path(str(base) + ".conteo").write_text("0", encoding="utf-8")
        recordatorios = Path(str(base) + ".recordatorios")
        if recordatorios.exists():
            recordatorios.write_text("0", encoding="utf-8")
        _tocar(trabajo)
        return 0

    # La llamada que atiende UNO de los dos archivos no cuenta como trabajo, y
    # sobre todo NO toca la marca. Tocarla la dejaria unas milesimas mas nueva
    # que el archivo que esta misma llamada acaba de escribir, o sea que ese
    # archivo se leeria como "sin atender" para siempre y la alarma no se
    # apagaria nunca. Con un solo archivo el defecto no se veia, porque el
    # CLAUDE.md era el ultimo en escribirse y la comparacion usaba la marca
    # anterior. Medido el 9 ago 2026 con la secuencia real, sin fechar mtimes.
    if marca_trabajo is not None and _acaba_de_atender(proy, marca_trabajo):
        return 0

    entrada = datos.get("tool_input") or {}

    # Registrar el trabajo no es trabajo: sin esto, el commit que va despues de
    # escribir la bitacora la volveria a marcar como desactualizada.
    if datos.get("tool_name") == "Bash":
        cmd = (entrada.get("command") or "").strip()
        if cmd.startswith("cd "):
            cmd = cmd[3:]
        if " && " in cmd:
            cmd = cmd.split(" && ", 1)[1]
        if cmd.startswith(("git ", "gh ")):
            return 0

    conteo = Path(str(base) + ".conteo")
    _dir_marcas().mkdir(parents=True, exist_ok=True)
    conteo.write_text(str(_leer_entero(conteo) + 1), encoding="utf-8")
    _tocar(trabajo)
    return 0


def _limpiar_marcas_viejas():
    corte = time.time() - RETENCION_DIAS * 86400
    if not _dir_marcas().is_dir():
        return
    for ruta in _dir_marcas().iterdir():
        if ruta.name == _ruta_log().name:
            continue
        try:
            if ruta.is_file() and ruta.stat().st_mtime < corte:
                ruta.unlink()
        except OSError:
            pass


def verificar():
    if os.environ.get("BITACORA_EN_CIERRE") == "1":
        return 0        # la sesion que escribe la bitacora no se bloquea a si misma

    cfg = _config()
    datos = _payload()
    sid, proy = _contexto(datos, cfg)
    if not sid:
        return 0

    _limpiar_marcas_viejas()
    base = _base(sid, proy, cfg["raiz"])
    recordatorios = Path(str(base) + ".recordatorios")

    if _leer_entero(Path(str(base) + ".conteo")) < cfg["umbral"]:
        return 0

    if not _hay_pendiente(base, proy, cfg["umbral"]):
        # Se rearma el contador SOLO cuando la bitacora si se escribio. Sin esto
        # el tope se agota una vez y el hook queda mudo el resto de la sesion,
        # justo cuando mas material hay que registrar.
        if recordatorios.exists():
            recordatorios.write_text("0", encoding="utf-8")
        return 0

    if _leer_entero(recordatorios) >= cfg["max_recordatorios"]:
        return 0

    # razon se arma ANTES de subir el contador de recordatorios, a proposito.
    # cfg["instruccion"].format() puede reventar con KeyError si el
    # bitacora.json del usuario trae una plantilla invalida; ese error no
    # tumba el hook (lo atrapa _punto_de_entrada), pero si esto se hiciera al
    # reves el contador ya habria subido antes del fallo. Como la config
    # invalida es persistente, dos vueltas agotan max_recordatorios y el
    # bloqueo queda mudo el resto de la sesion aunque el usuario corrija su
    # plantilla, que es el mismo modo de fallar en silencio que este
    # mecanismo entero intenta evitar.
    falta = _que_falta(proy, _mtime(Path(str(base) + ".trabajo")) or 0)
    if falta == ["pendientes.md"]:
        # La bitacora ya esta. Decir "todavia no se escribe" aqui hacia que la
        # sesion la reescribiera para callar el aviso, sin tocar lo que de
        # verdad faltaba.
        encabezado = (
            "Antes de cerrar la sesion: la bitacora ya esta, pero "
            f"{proy / 'pendientes.md'} quedo sin revisar despues del trabajo. "
            "Atiendelo con el punto 5. Si lo revisaste y queda igual, corre "
            f"{_comando_revisado(proy)} para dejar constancia."
        )
    else:
        encabezado = (
            "Antes de cerrar la sesion: esta sesion tuvo trabajo real y todavia "
            f"no se escribe su bitacora en {_ruta_bitacora(proy)}."
        )
    razon = encabezado + "\n\n" + _instruccion(cfg, proy)
    _dir_marcas().mkdir(parents=True, exist_ok=True)
    recordatorios.write_text(str(_leer_entero(recordatorios) + 1), encoding="utf-8")
    print(json.dumps({"decision": "block", "reason": razon}))
    return 0


def _apuntar(texto):
    _dir_marcas().mkdir(parents=True, exist_ok=True)
    # Directivas explicitas, no "%F %T": son C99 y funcionan bajo la UCRT de
    # Windows, pero no hay necesidad de depender de eso pudiendo ser literal.
    marca = time.strftime("%Y-%m-%d %H:%M:%S")
    with open(_ruta_log(), "a", encoding="utf-8") as fh:
        fh.write(f"{marca}  {texto}\n")


def _ruta_transcripcion(sid):
    """La salida completa (stdout+stderr) del escritor headless, por sesion.

    cierres.log es el UNICO canal de diagnostico de este mecanismo y
    INSTALACION.md manda ahi al cliente. Si ademas carga la transcripcion
    completa del modelo (parrafos largos), las lineas de estado quedan
    enterradas entre ellos. Separar el transcript no es cosmetico: es
    proteger el canal que existe para que un fallo nunca sea invisible.
    """
    return _dir_marcas() / f"escritor-{sid}.log"


def _marca_proyecto_cerrando(proy, raiz):
    """Marca de PROYECTO: hay un escritor corriendo para el, sin importar
    que sesion lo disparo.

    La guarda .cierre-intentado en _cerrar_uno es por sesion. Pero
    "cerrar --proyecto" (la ruta del lanzador) itera TODAS las sesiones con
    trabajo pendiente de un proyecto -- las marcas de trabajo viven 3 dias,
    asi que puede haber varias a la vez -- y sin esta marca de proyecto, un
    solo "cerrar --proyecto" fan-out varios escritores sobre el mismo
    CLAUDE.md al mismo tiempo. Es una carrera de escritura real, no teorica:
    paso en la sesion del 2 de agosto de 2026.

    El nombre no lleva "__" seguido de ".trabajo": a proposito, para no
    coincidir con el patron "<sid>__<slug>.trabajo" que usan tanto
    "cerrar --proyecto" como pendiente() para listar sesiones. La limpieza
    de tres dias la barre igual que cualquier otra marca, por mtime, sin
    necesitar caso especial.
    """
    return _dir_marcas() / f"proyecto-cerrando__{_slug(proy, raiz)}"


def _extras_de_lanzamiento():
    """Las banderas de Popen para desprender el proceso, aisladas del resto.

    Separada de _lanzar_escritura a proposito, sin tocar pathlib: mockear
    os.name en bloque revienta cualquier Path() que dependa de el
    (resolve(), expanduser(), incluso operaciones internas de "/"), asi que
    para poder probar la rama de Windows en Linux, la resolucion de rutas de
    _lanzar_escritura tiene que quedar completamente fuera de esta funcion.

    getattr con defecto, no el atributo directo: subprocess.DETACHED_PROCESS
    y CREATE_NEW_PROCESS_GROUP no existen fuera de Windows, y esta rama
    tiene que poder probarse en Linux simulando os.name="nt" sin reventar
    con AttributeError.
    """
    if os.name == "nt":
        return {
            "creationflags": (
                getattr(subprocess, "DETACHED_PROCESS", 0)
                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            )
        }
    return {"start_new_session": True}


def _lanzar_escritura(sid, proy, cfg):
    """Dispara la escritura y regresa de inmediato.

    Antes esto lanzaba un hilo no demonio, o sea que el proceso del hook no
    podia salir hasta que terminara la sesion headless: hasta 600 segundos,
    contra los 10 que le da SessionEnd. Funcionaba por suerte, no por diseno.

    Ahora lanza un proceso desprendido que corre este mismo archivo con el
    subcomando "escribir", y ese proceso es el que espera. El hook no espera a
    nadie.

    cfg no se usa aqui: el disparador no necesita la configuracion, solo el
    proceso desprendido (escribir) la vuelve a leer por su cuenta. Se conserva
    en la firma a proposito, para no romper a quien ya la llama con tres
    argumentos; no es un descuido que valga "limpiar".
    """
    argumentos = [
        sys.executable, str(Path(__file__).resolve()), "escribir", sid, str(proy)
    ]
    extras = _extras_de_lanzamiento()
    subprocess.Popen(
        argumentos,
        cwd=str(proy),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        **extras,
    )


def escribir(argv):
    """La sesion headless que de verdad escribe la bitacora.

    Corre en un proceso propio, desprendido del hook. Tambien sirve para
    diagnosticar a mano:  bitacora.py escribir <session-id> <ruta-proyecto>

    Un hook de SessionEnd no puede hacer trabajar al modelo de la sesion que
    termina, porque en ese punto ya salio del loop. Por eso esto no "pide" la
    bitacora: retoma esa misma sesion y la escribe.
    """
    if len(argv) < 2:
        _apuntar("escribir sin argumentos suficientes")
        return 1

    cfg = _config()
    sid = argv[0]
    proy = _resolver(argv[1])

    # La marca de proyecto se calcula ya, no solo tras validar: si el
    # lanzamiento la creo, este proceso es el unico responsable de quitarla,
    # sin importar por donde salga (proyecto invalido, plantilla mala,
    # excepcion). Sin el finally de abajo, cualquier salida temprana deja el
    # proyecto entero bloqueado hasta que venza TIEMPO_CIERRE.
    marca_proy = None
    if proy is not None:
        try:
            marca_proy = _marca_proyecto_cerrando(proy, cfg["raiz"])
        except (ValueError, OSError):
            marca_proy = None

    try:
        if not _proyecto_valido(proy, cfg["raiz"]):
            _apuntar(f"escribir omitido  proyecto no valido  {argv[1]}")
            return 0

        try:
            instruccion = _instruccion(cfg, proy)
        except Exception as error:
            # Separado del try de abajo a proposito: si esto revienta, el
            # proceso nunca llega a abrir Claude Code, asi que el registro
            # tiene que decir "plantilla mala" y no confundirse con un fallo
            # de lanzamiento.
            _apuntar(f"cierre fallo  plantilla de instruccion invalida  {error!r}  sid={sid}")
            return 0

        entorno = dict(os.environ, BITACORA_EN_CIERRE="1")
        transcripcion = _ruta_transcripcion(sid)
        proceso = None
        try:
            _dir_marcas().mkdir(parents=True, exist_ok=True)
            with open(transcripcion, "a", encoding="utf-8") as registro:
                proceso = subprocess.Popen(
                    [cfg["claude_bin"], "-p", "--resume", sid,
                     "--permission-mode", "acceptEdits",
                     "--allowedTools", ",".join(cfg["herramientas"])],
                    cwd=str(proy), env=entorno,
                    stdin=subprocess.PIPE, stdout=registro, stderr=registro,
                )
                # El prompt va por STDIN, no como argumento posicional: en
                # modo --resume la forma posicional falla con "No deferred
                # tool marker found in the resumed session" y ademas sale con
                # rc=0, o sea que el fallo es silencioso.
                proceso.communicate(instruccion.encode("utf-8"),
                                    timeout=TIEMPO_CIERRE)
            _apuntar(
                f"cierre terminado  rc={proceso.returncode}  sid={sid}  "
                f"transcripcion={transcripcion}"
            )
            if proceso.returncode == 0:
                _tocar(Path(str(_base(sid, proy, cfg["raiz"])) + ".cierre-hecho"))
        except subprocess.TimeoutExpired:
            # communicate NO mata el proceso al vencer el plazo, solo deja de
            # esperarlo. Sin este kill queda una sesion de Claude Code colgada.
            if proceso is not None:
                try:
                    proceso.kill()
                    proceso.communicate()
                except Exception:
                    pass
            _apuntar(
                f"cierre vencido  a los {TIEMPO_CIERRE}s  sid={sid}  "
                f"transcripcion={transcripcion}"
            )
        except Exception as error:
            _apuntar(f"cierre fallo  {error!r}  sid={sid}  transcripcion={transcripcion}")
        return 0
    finally:
        if marca_proy is not None:
            try:
                marca_proy.unlink()
            except OSError:
                pass
        if cfg["respaldo"] and _proyecto_valido(proy, cfg["raiz"]):
            try:
                respaldar_proyecto(proy, cfg)
            except Exception as error:
                _apuntar(f"respaldo fallo  {error!r}  proy={proy}")


def cerrar(argv):
    if os.environ.get("BITACORA_EN_CIERRE") == "1":
        return 0        # la sesion que escribe la bitacora no dispara otra

    cfg = _config()

    # Modo por proyecto: el lanzador sabe que proyecto cierra pero no el id de
    # la sesion de Claude Code.
    if argv and argv[0] == "--proyecto":
        if len(argv) < 2:
            return 0
        proy = _resolver(argv[1])
        if not _proyecto_valido(proy, cfg["raiz"]):
            return 0
        slug = _slug(proy, cfg["raiz"])
        if not _dir_marcas().is_dir():
            return 0
        escritor = False
        for marca in _dir_marcas().glob(f"*__{slug}.trabajo"):
            base = Path(str(marca)[: -len(".trabajo")])
            if not _hay_pendiente(base, proy, cfg["umbral"]):
                continue
            sid = base.name.split("__", 1)[0]
            escritor = _cerrar_uno(sid, proy, cfg) or escritor
        if cfg["respaldo"] and not escritor:
            _lanzar_respaldo(proy)
        return 0

    datos = _payload()
    sid, proy = _contexto(datos, cfg)
    if not sid:
        return 0
    # Sin escritor de bitacora, el respaldo sale ya; con escritor, lo corre
    # el propio escritor al terminar, para que suba tambien lo que escribio.
    if not _cerrar_uno(sid, proy, cfg) and cfg["respaldo"]:
        _lanzar_respaldo(proy)
    return 0


def _cerrar_uno(sid, proy, cfg):
    """Lanza el escritor si hace falta. Verdadero si hay uno en camino."""
    base = _base(sid, proy, cfg["raiz"])
    if not _hay_pendiente(base, proy, cfg["umbral"]):
        return False

    # Idempotencia POR SESION: el cierre puede dispararse por dos rutas casi
    # a la vez (la llamada del lanzador y el hook SessionEnd) para la MISMA
    # sesion. Sin esta guarda salen dos escritores sobre el mismo CLAUDE.md.
    intento = Path(str(base) + ".cierre-intentado")
    anterior = _mtime(intento)
    if anterior is not None:
        edad = int(time.time() - anterior)
        if edad < VENTANA_CIERRE:
            _apuntar(f"cierre omitido  ya se intento hace {edad}s  sid={sid}")
            return True

    # Idempotencia POR PROYECTO: protege el recurso real (el CLAUDE.md), no
    # solo la sesion que dispara el cierre. "cerrar --proyecto" itera TODAS
    # las sesiones con trabajo pendiente de un proyecto, asi que la guarda de
    # arriba no alcanza: dos sesiones distintas del mismo proyecto pasan cada
    # una su propia comprobacion y lanzan dos escritores igual. Un escritor
    # que se cuelgue no bloquea para siempre: pasado TIEMPO_CIERRE (el mismo
    # plazo que le da communicate) se trata como abandonado.
    marca_proy = _marca_proyecto_cerrando(proy, cfg["raiz"])
    corriendo = _mtime(marca_proy)
    if corriendo is not None:
        edad_proy = int(time.time() - corriendo)
        if edad_proy < TIEMPO_CIERRE:
            _apuntar(
                f"cierre no lanzado  ya hay un escritor corriendo en el "
                f"proyecto hace {edad_proy}s  sid={sid}"
            )
            return True
        _apuntar(
            f"marca de proyecto vencida hace {edad_proy}s, se ignora  sid={sid}"
        )

    _tocar(marca_proy)
    try:
        _lanzar_escritura(sid, proy, cfg)
    except Exception as error:
        # Un lanzamiento que revienta no puede dejar "cierre disparado" como
        # ultima linea: se leeria como "sigue corriendo", y sin esto
        # .cierre-intentado seguiria bloqueando el reintento otros 120s pese
        # a que nunca hubo escritor. Se limpia la marca de proyecto ya, sin
        # esperar a que venza sola.
        _apuntar(f"cierre no lanzado  {error!r}  sid={sid}")
        try:
            marca_proy.unlink()
        except OSError:
            pass
        return False

    _apuntar(f"cierre disparado  sid={sid}  proy={proy}")
    _tocar(intento)
    return True


# --------------------------------------------------------------------------
# Respaldo: cada proyecto en su propio repositorio privado de GitHub
#
# Nace del 28 de agosto de 2026: a un cliente le trono el disco de la laptop y
# perdio su carpeta de proyectos entera, sin copia. Corre en codigo y sin
# modelo, al cerrar cada sesion, asi que cuesta cero uso de Claude. Se enciende
# con "respaldo": true en bitacora.json; apagado se queda quieto.

_CANDIDATOS_GH = ("/usr/bin/gh", "/usr/local/bin/gh", "/opt/homebrew/bin/gh",
                  r"C:\Program Files\GitHub CLI\gh.exe")
_CANDIDATOS_GIT = ("/usr/bin/git", "/usr/local/bin/git", "/opt/homebrew/bin/git",
                   r"C:\Program Files\Git\cmd\git.exe")
VENTANA_RESPALDO = 300
TIEMPO_GIT = 180


def _ejecutable(nombre, candidatos):
    """Como _ejecutable_claude: los hooks no heredan el PATH interactivo."""
    hallado = shutil.which(nombre)
    if hallado:
        return hallado
    for candidato in candidatos:
        if Path(candidato).is_file():
            return candidato
    return nombre


def _sin_ventana():
    if os.name == "nt":
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    return {}


def _correr_en(proy, argumentos):
    """(codigo, salida) de una orden corrida en el proyecto. Nunca lanza."""
    try:
        r = subprocess.run(argumentos, cwd=str(proy), capture_output=True,
                           text=True, encoding="utf-8", errors="replace",
                           timeout=TIEMPO_GIT, stdin=subprocess.DEVNULL,
                           **_sin_ventana())
        return r.returncode, ((r.stdout or "") + (r.stderr or "")).strip()
    except Exception as error:
        return 1, repr(error)


def _git(proy, cfg, *args):
    return _correr_en(proy, [cfg["git_bin"], *args])


def _remoto_es_privado(proy, cfg):
    """True, False, o None si no se pudo saber (sin gh, sin red, otro sitio)."""
    codigo, salida = _correr_en(
        proy, [cfg["gh_bin"], "repo", "view", "--json", "visibility",
               "-q", ".visibility"])
    if codigo != 0:
        return None
    valor = salida.strip().splitlines()[-1].upper() if salida.strip() else ""
    if valor == "PRIVATE":
        return True
    if valor in ("PUBLIC", "INTERNAL"):
        return False
    return None


def _crear_remoto(proy, cfg):
    """Crea el repositorio privado en la cuenta de gh y lo deja como origin.

    Devuelve None si salio bien, o el texto del error.
    """
    codigo, salida = _correr_en(
        proy, [cfg["gh_bin"], "repo", "create", proy.name, "--private",
               "--source", str(proy), "--remote", "origin"])
    if codigo != 0:
        return f"no se pudo crear el repositorio privado {proy.name}: {salida[-300:]}"
    return None


def _ruta_estado_respaldo(proy, cfg):
    return _dir_marcas() / f"respaldo__{_slug(proy, cfg['raiz'])}.json"


def _guardar_estado_respaldo(proy, cfg, ok, detalle):
    estado = {"ok": ok, "detalle": detalle,
              "cuando": time.strftime("%Y-%m-%d %H:%M")}
    try:
        _dir_marcas().mkdir(parents=True, exist_ok=True)
        _ruta_estado_respaldo(proy, cfg).write_text(
            json.dumps(estado, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    _apuntar(f"respaldo {'listo' if ok else 'fallo'}  {detalle}  proy={proy}")
    return estado


def respaldar_proyecto(proy, cfg):
    """Confirma lo que haya cambiado y lo sube al repositorio privado.

    Devuelve un dict con "estado"; cuando hubo intento, tambien "ok" y
    "detalle", y ese resultado queda guardado para el aviso de arranque.
    """
    if not cfg["respaldo"]:
        return {"estado": "apagado"}

    if not (proy / ".git").exists():
        codigo, salida = _git(proy, cfg, "rev-parse", "--show-toplevel")
        if codigo == 0 and salida:
            # El proyecto vive dentro del repositorio de otra carpeta: ese
            # repositorio es de alguien mas y aqui no se toca.
            return {"estado": "dentro de otro repositorio"}
        codigo, salida = _git(proy, cfg, "init", "-q", "-b", "main")
        if codigo != 0:
            codigo, salida = _git(proy, cfg, "init", "-q")
        if codigo != 0:
            return dict(estado="intentado", **_guardar_estado_respaldo(
                proy, cfg, False, f"no se pudo iniciar git: {salida[-200:]}"))

    codigo, origen = _git(proy, cfg, "remote", "get-url", "origin")
    tiene_origen = codigo == 0 and bool(origen)
    privado = _remoto_es_privado(proy, cfg) if tiene_origen else True
    if privado is False:
        # Un repositorio publico jamas recibe un respaldo automatico: lo que
        # hay en un proyecto de cliente (contratos, montos) no se publica.
        return dict(estado="intentado", **_guardar_estado_respaldo(
            proy, cfg, False,
            "el repositorio remoto es público; el respaldo automático se salta"))

    _git(proy, cfg, "add", "-A")
    cambios, _ = _git(proy, cfg, "diff", "--cached", "--quiet")
    if cambios != 0:
        identidad = []
        codigo, correo = _git(proy, cfg, "config", "user.email")
        if codigo != 0 or not correo:
            identidad = ["-c", "user.name=Respaldo automatico",
                         "-c", "user.email=respaldo@localhost"]
        mensaje = "Respaldo automático " + time.strftime("%Y-%m-%d %H:%M")
        codigo, salida = _git(proy, cfg, *identidad, "commit", "-q", "-m", mensaje)
        if codigo != 0:
            return dict(estado="intentado", **_guardar_estado_respaldo(
                proy, cfg, False, f"no se pudo confirmar: {salida[-200:]}"))

    if not tiene_origen:
        error = _crear_remoto(proy, cfg)
        if error:
            return dict(estado="intentado", **_guardar_estado_respaldo(
                proy, cfg, False, error))
    elif privado is None:
        return dict(estado="intentado", **_guardar_estado_respaldo(
            proy, cfg, False,
            "los cambios quedaron confirmados en la máquina, pero no se pudo "
            "comprobar que el repositorio remoto sea privado, así que no se subieron"))

    codigo, _ = _git(proy, cfg, "rev-parse", "--verify", "-q", "HEAD")
    if codigo != 0:
        return dict(estado="intentado", **_guardar_estado_respaldo(
            proy, cfg, True, "proyecto vacío, todavía sin archivos que subir"))
    codigo, salida = _git(proy, cfg, "push", "-q", "-u", "origin", "HEAD")
    if codigo != 0:
        return dict(estado="intentado", **_guardar_estado_respaldo(
            proy, cfg, False, f"no se pudo subir: {salida[-300:]}"))
    return dict(estado="intentado", **_guardar_estado_respaldo(
        proy, cfg, True, "subido"))


def _aviso_de_respaldo(proy, cfg):
    try:
        estado = json.loads(_ruta_estado_respaldo(proy, cfg).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(estado, dict) or estado.get("ok") is not False:
        return None
    return (
        "AVISO DE RESPALDO.\n\n"
        f"El ultimo respaldo de este proyecto en GitHub fallo ({estado.get('cuando')}): "
        f"{estado.get('detalle')}.\n\n"
        "Antes de arrancar con lo que el usuario pida, diselo en una linea, en "
        "palabras simples: mientras esto falle, su trabajo de este proyecto vive "
        "solo en esta computadora. Ofrece revisarlo; el respaldo se vuelve a "
        "intentar solo al cerrar cada sesion."
    )


def _lanzar_respaldo(proy):
    """Corre el respaldo en un proceso desprendido: git push puede tardar."""
    marca = _dir_marcas() / f"respaldando__{_slug(proy, _config()['raiz'])}"
    anterior = _mtime(marca)
    if anterior is not None and time.time() - anterior < VENTANA_RESPALDO:
        return
    try:
        _dir_marcas().mkdir(parents=True, exist_ok=True)
        _tocar(marca)
        subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "respaldar", str(proy)],
            cwd=str(proy), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, close_fds=True, **_extras_de_lanzamiento())
    except Exception as error:
        _apuntar(f"respaldo no lanzado  {error!r}  proy={proy}")


def respaldar(argv):
    """bitacora.py respaldar <ruta-proyecto>: tambien sirve a mano."""
    if not argv:
        return 1
    cfg = _config()
    proy = _resolver(argv[0])
    if not _proyecto_valido(proy, cfg["raiz"]):
        return 0
    try:
        resultado = respaldar_proyecto(proy, cfg)
    finally:
        try:
            (_dir_marcas() / f"respaldando__{_slug(proy, cfg['raiz'])}").unlink()
        except OSError:
            pass
    if sys.stdout and sys.stdout.isatty():
        print(json.dumps(resultado, ensure_ascii=False))
    return 0


def pendiente():
    """SessionStart: red de seguridad para sesiones que murieron sin registrar.

    Si una sesion anterior de este proyecto murio de forma abrupta no se
    disparo ni Stop ni SessionEnd, pero las marcas en disco sobreviven a esa
    muerte, asi que aqui se detecta y se recoge. En el peor caso se registra
    una sesion tarde, que es mejor que perderla.
    """
    if os.environ.get("BITACORA_EN_CIERRE") == "1":
        return 0        # la sesion que escribe la bitacora no se avisa a si misma

    cfg = _config()
    datos = _payload()
    bruto = datos.get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    proy = _resolver(bruto)
    if not _proyecto_valido(proy, cfg["raiz"]):
        return 0
    if not _dir_marcas().is_dir():
        return 0

    aviso_respaldo = _aviso_de_respaldo(proy, cfg) if cfg["respaldo"] else None

    slug = _slug(proy, cfg["raiz"])
    sesion_actual = datos.get("session_id")
    huerfanas = []
    for marca in _dir_marcas().glob(f"*__{slug}.trabajo"):
        base = Path(str(marca)[: -len(".trabajo")])
        sid = base.name.split("__", 1)[0]
        if sid == sesion_actual:
            continue
        if _hay_pendiente(base, proy, cfg["umbral"]):
            huerfanas.append(sid)

    if not huerfanas:
        if aviso_respaldo:
            print(json.dumps({"hookSpecificOutput": {
                "hookEventName": "SessionStart", "additionalContext": aviso_respaldo}}))
        return 0

    instruccion = _instruccion(cfg, proy)
    aviso = (
        "AVISO DE BITACORA PENDIENTE.\n\n"
        f"{len(huerfanas)} sesion(es) anterior(es) de este proyecto terminaron "
        "sin registrar su trabajo, probablemente porque el proceso murio sin "
        f"cierre limpio. Identificadores: {' '.join(huerfanas)}.\n\n"
        "Antes de arrancar con lo que el usuario pida, avisale en una linea que "
        "hay bitacora pendiente y ofrece recuperarla. Si acepta, revisa esas "
        "sesiones o el historial de git del proyecto para reconstruir que paso, "
        "y despues:\n\n"
        f"{instruccion}\n\n"
        "No lo hagas sin avisarle: puede que prefiera atender primero lo suyo."
    )
    if aviso_respaldo:
        aviso = aviso_respaldo + "\n\n" + aviso
    # ensure_ascii por defecto (True): la salida queda pura ASCII con \uXXXX
    # para lo que no lo sea. sys.stdout en Windows es la codepage local del
    # sistema (cp1252), no UTF-8, porque el stdout del hook es un pipe. Sin
    # esto, un acento en la instruccion configurada revienta con
    # UnicodeEncodeError o sale como mojibake, y el fallo cae en el mismo
    # camino silencioso de un error no atrapado.
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": aviso,
        }
    }))
    return 0


def revisado(argv):
    """La sesion reviso pendientes.md y lo dejo igual a proposito.

    Uso:  bitacora.py revisado <ruta-proyecto>
    Lo corre la sesion, o el escritor del cierre, por indicacion del punto 5.
    """
    if not argv:
        return 0
    cfg = _config()
    proy = _resolver(argv[0])
    if not _proyecto_valido(proy, cfg["raiz"]):
        return 0
    _tocar(_marca_revisado(proy, cfg["raiz"]))
    print(f"pendientes.md de {_slug(proy, cfg['raiz'])} quedo como revisado")
    return 0


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    orden, resto = sys.argv[1], sys.argv[2:]
    if orden == "marcar":
        return marcar()
    if orden == "verificar":
        return verificar()
    if orden == "cerrar":
        return cerrar(resto)
    if orden == "pendiente":
        return pendiente()
    if orden == "escribir":
        return escribir(resto)
    if orden == "respaldar":
        return respaldar(resto)
    if orden == "revisado":
        return revisado(resto)
    print(f"orden no reconocida: {orden}", file=sys.stderr)
    return 1


def _punto_de_entrada():
    """Envoltura de main() que nunca deja escapar una excepcion.

    _tocar y conteo.write_text (entre otras escrituras de marcar/verificar/
    cerrar/pendiente) no estan blindadas: un ~/.cache sin permisos, disco
    lleno, o un antivirus de Windows bloqueando el archivo revientan con
    OSError en CADA invocacion de marcar. Sin este envoltorio esa excepcion
    solo llegaba a stderr, que Claude Code no muestra, asi que el mecanismo
    quedaba muerto para siempre sin dejar rastro en cierres.log.

    _apuntar tambien puede fallar (la misma causa: sin permisos, disco
    lleno), asi que va en su propio try/except: un log roto no puede
    impedir que este envoltorio termine limpio.
    """
    try:
        return main()
    except Exception as error:
        try:
            _apuntar(f"fallo no atrapado  {error!r}")
        except Exception:
            pass
        # Nunca tumbar la sesion del usuario por un fallo de la bitacora.
        print(f"bitacora: {error!r}", file=sys.stderr)
        return 0


if __name__ == "__main__":
    sys.exit(_punto_de_entrada())
