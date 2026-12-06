#!/bin/sh
# Installs the dependencies that `atta-video doctor` reports as missing
# (macOS only), after asking for confirmation, then runs doctor again.
set -eu

uso() {
	cat <<'EOF'
uso: install.sh [-h]

Instala en macOS las dependencias que «atta-video doctor» marca con ✗ y
vuelve a ejecutar doctor. Antes de instalar muestra los comandos y pide
confirmación (responde «s»). No pide permisos de administrador ni toca la
configuración del shell.
La voz local y ELEVENLABS_API_KEY se configuran a mano: se muestran como
pasos manuales. También copia la skill a ~/.claude/skills/atta-video/.
Por ahora solo se soporta macOS.

opciones:
  -h, --help  Muestra esta ayuda y sale.
EOF
}

if [ "$#" -gt 0 ]; then
	case "$1" in
	-h | --help)
		uso
		exit 0
		;;
	*)
		printf 'Argumento no reconocido: %s. Usa --help para ver la ayuda.\n' "$1" >&2
		exit 2
		;;
	esac
fi

if [ "$(uname)" != "Darwin" ]; then
	echo "Por ahora solo se soporta macOS" >&2
	exit 1
fi

if ! command -v atta-video >/dev/null 2>&1; then
	echo "No se encontró atta-video en el PATH: instálalo con «python3 -m pip install -e .» y vuelve a ejecutar install.sh" >&2
	exit 1
fi

# Install the Claude skill next to the dependency check, so it is in place even
# if the user declines the installation or doctor ends red.
if [ -z "${HOME:-}" ]; then
	echo "HOME no está definido: defínelo y vuelve a ejecutar install.sh" >&2
	exit 1
fi
origen="$(cd "$(dirname "$0")" && pwd)/skill/SKILL.md"
destino="$HOME/.claude/skills/atta-video"
if [ ! -f "$origen" ]; then
	echo "No se encontró la skill en $origen: restaura la carpeta skill/ junto a install.sh y vuelve a ejecutar install.sh" >&2
	exit 1
fi
if ! mkdir -p "$destino" 2>/dev/null || ! cp "$origen" "$destino/SKILL.md" 2>/dev/null; then
	echo "No se pudo copiar la skill a $destino: revisa los permisos de ese directorio y vuelve a ejecutar install.sh" >&2
	exit 1
fi
printf 'Skill instalada en %s\n' "$destino/SKILL.md"

nl='
'
codigo=0
salida=$(atta-video doctor) || codigo=$?
printf '%s\n' "$salida"

# Collect the "  Instalar: <command>" line that follows each "✗ <name>".
comandos=""
manuales=""
nombre=""
while IFS= read -r linea; do
	case "$linea" in
	"✗ "*)
		nombre=${linea#"✗ "}
		;;
	"  Instalar: "*)
		comando=${linea#"  Instalar: "}
		if [ -n "$nombre" ]; then
			case "$nombre:$comando" in
			"ELEVENLABS_API_KEY:"* | "rhubarb:"*)
				manuales="$manuales  $nombre (opcional): $comando$nl"
				;;
			"voz local:"* | *":Ajustes del Sistema"*)
				manuales="$manuales  $nombre: $comando$nl"
				;;
			*)
				comandos="$comandos$comando$nl"
				;;
			esac
		fi
		nombre=""
		;;
	*)
		nombre=""
		;;
	esac
done <<EOF
$salida
EOF

if [ -n "$manuales" ]; then
	printf '\nPasos manuales (install.sh no los ejecuta):\n%s' "$manuales"
fi

if [ -z "$comandos" ]; then
	exit "$codigo"
fi

printf '\nSe instalará:\n'
set -f
IFS=$nl
for comando in $comandos; do
	printf '  %s\n' "$comando"
done
unset IFS
set +f

printf '¿Instalar? [s/N] '
respuesta=""
read -r respuesta || respuesta=""
case "$respuesta" in
s | S) ;;
*)
	printf '\nNo se instaló nada.\n'
	exit 1
	;;
esac

set -f
IFS=$nl
for comando in $comandos; do
	case "$comando" in
	brew\ *)
		if ! command -v brew >/dev/null 2>&1; then
			echo "Falta Homebrew: instálalo desde https://brew.sh y vuelve a ejecutar install.sh" >&2
			exit 1
		fi
		;;
	esac
done

for comando in $comandos; do
	case "$comando" in
	npm\ *)
		# Checked here, not up front: brew install node may have run above.
		if ! command -v npm >/dev/null 2>&1; then
			echo "Falta npm: instala node con «brew install node» y vuelve a ejecutar install.sh" >&2
			exit 1
		fi
		;;
	esac
	printf 'Ejecutando: %s\n' "$comando"
	if ! sh -c "$comando"; then
		printf 'Falló: %s\n' "$comando" >&2
		exit 1
	fi
done
unset IFS
set +f

printf '\n'
exec atta-video doctor
