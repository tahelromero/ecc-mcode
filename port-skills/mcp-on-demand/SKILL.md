---
name: mcp-on-demand
description: 'Request and connect an MCP server on the spot when a task needs one that is not configured yet. Use when a skill, agent or workflow depends on an MCP server (Context7 for live library docs, and others) and that server is missing, unauthorized, or its tools are unavailable — never fake the result of a tool you do not have.'
metadata:
  origin: ecc-port
  kind: policy
---

# MCP bajo demanda

Una tarea puede necesitar un servidor MCP que todavia no esta conectado. La
forma correcta de resolverlo es **pedirlo y conectarlo en ese momento**, no
suponer que sus herramientas existen.

## Cuando aplicar esta skill

- Una skill o un agente dice "usa Context7", "consulta la documentacion actual"
  o similar, y el servidor MCP no esta configurado o no responde.
- Una herramienta aparece en la documentacion de la tarea pero no entre las
  disponibles.
- El usuario pide una capacidad que solo puede venir de un servidor MCP.

## Procedimiento

### 1. Comprobar, no suponer

Antes de nada, mira que hay realmente configurado:

- **MiniMax Code**: la herramienta `mcp list` (o `mcp_server_list`).
- **ZCode**: el bloque `mcp.servers` de `~/.zcode/cli/config.json`.

Si el servidor ya esta, el problema no es de configuracion: sigue con la
tarea y no apliques este procedimiento.

### 2. Identificar el servidor exacto

Los proveedores que este port conoce estan en el fichero
`references/mcp-providers.yaml`, que va junto a esta skill, con su
transporte, su URL y su metodo de autenticacion. Si el servidor necesario no
esta en ese registro, busca su documentacion oficial y saca de ahi los tres
datos: **transporte, URL y como se autentica**.

No inventes URLs de endpoints ni nombres de cabeceras de autenticacion. Si no
puedes confirmar el endpoint en la documentacion oficial del proveedor,
preguntale al usuario en vez de configurarlo a ciegas.

### 3. Pedirlo al usuario

Presenta la peticion con estos datos, y para:

- **Nombre** del servidor, tal como aparecera en la configuracion.
- **Transporte**: `stdio`, `http`, `streamable-http` o `sse`.
- **Endpoint**: la URL completa, o el comando si es local.
- **Autenticacion**: que hace falta exactamente (OAuth en el navegador, API key
  en un cliente concreto, ninguna).
- **Que desbloquea**: que parte de la tarea depende de el.

Pide confirmacion explicita antes de tocar la configuracion. Una peticion de
este skill es una peticion de autorizacion: no la tomes como un "dale" al
vuelo.

**La credencial la introduce el usuario, no tu.** Si hace falta una API key o
un OAuth, el usuario lo hace en su navegador o en su cliente MCP. Tu solo
configuras el servidor; nunca escribas, imprimas ni repitas el valor de un
secreto.

### 4. Configurar

- **MiniMax Code**: `mcp_server_create` con el nombre, el transporte y el
  endpoint. Los valores de `env` y `headers` son de solo escritura: se pueden
  escribir pero nunca se devuelven ni se muestran.
- **ZCode**: el bloque `mcp.servers` de `~/.zcode/cli/config.json`.

Configurar no es conectar. Un servidor remoto puede necesitar que el usuario
complete el OAuth en el navegador.

### 5. Verificar y reportar por separado

Vuelve a listar los servidores y comprueba que el nuevo aparece y que sus
herramientas estan disponibles. Reporta las dos cosas por separado:

- **Configuracion**: el servidor esta declarado y habilitado.
- **Conectividad**: las herramientas responden.

Nunca digas que un servidor esta "conectado" o "listo" solo porque la
configuracion se guardo. Si la parte de conectividad no la has comprobado, dilo
asi.

### 6. Volver a la tarea

Si el servidor responde, sigue con la tarea original. Si no, continua con lo
que puedas hacer sin el y dilo con claridad: que parte queda sin cubrir y por
que.

## Reglas de fondo

- **Nunca simules la salida de una herramienta que no tienes.** Si no puedes
  consultar la documentacion actual, dilo. Inventar una API para rellenar un
  hueco es el peor resultado posible.
- **No pidas un servidor que no hace falta.** Pedir autorizacion para algo
  que no se va a usar gasta la confianza del usuario.
- **Una peticion, un servidor.** Si hacen falta varios, pidelos juntos en un
  solo mensaje, con la misma estructura.
- Si el usuario dice que no, sigue adelante sin el. No insistas.
