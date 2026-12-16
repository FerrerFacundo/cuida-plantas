# Cuida plantas 🪴

Web en Streamlit para controlar el riego y el abono de mis plantas en Buenos Aires.
Pensada para el celular: arriba lo que hay que regar **hoy**, con la cantidad de agua,
qué revisar antes y el clima del día.

## Qué hace

- **Hoy**: clima de hoy y de mañana (Open-Meteo), plantas para regar con sus ml, botón
  "Regué hoy" con nota opcional, lo que toca mañana y los abonos pendientes.
- **Plantas**: tarjeta con foto de cada planta, último y próximo riego, cantidad, abono,
  registro con otra fecha y consejos.
- **Historial**: todos los riegos y abonos con sus notas, promedio real entre riegos y
  opción para borrar un registro cargado por error.
- **Editar**: agregar, editar o eliminar plantas (días por estación, ml, abono, foto).

### Reglas de cálculo

- Próximo riego = último riego + días según la estación del mes del último riego:
  sep–oct primavera fresca · nov y mar primavera cálida · dic–feb verano · abr–may otoño · jun–ago invierno.
- ml: en verano se suma 20–25% y en invierno se resta 20–25%.
- Clima (no aplica a las suculentas):
  - máxima de 28 °C o más → se adelanta 1 día (2 días las de balcón al sol si pasó los 32 °C);
  - máxima de 16 °C o menos y nublado → las de adentro se estiran 2 días;
  - 5 mm de lluvia o más → aviso de que las del balcón probablemente no necesiten riego;
  - mínima de mañana de 5 °C o menos → aviso para entrar las suculentas del balcón.
- Abono: cada N días por planta, solo de septiembre a marzo.

## Estructura

```
app/app.py          ← la web
app/datos.py        ← clase Almacen: leer/guardar el JSON (GitHub o local)
app/logica.py       ← estaciones, próximos riegos, abono y clima
data/riego.json     ← los datos (plantas, riegos y abonos)
fotos/              ← una foto por planta
requirements.txt
.streamlit/config.toml
.streamlit/secrets.toml.ejemplo
abrir_web.bat       ← abre la app en la PC
```

Los datos viven en `data/riego.json`. En Streamlit Cloud la app los lee y los escribe
directamente en GitHub con la API de contenidos: cada riego queda como un commit, por
ejemplo `Riego: ✓ Potus 16/12`. Sin token (en la PC) guarda en el archivo local.

## Puesta en marcha

1. Crear el repo **privado** y vacío `FerrerFacundo/cuida-plantas` en github.com/new (sin README).
   Verificar que diga *Private*.
2. Crear un token fine-grained en https://github.com/settings/personal-access-tokens/new:
   solo el repo `cuida-plantas`, permiso **Contents: Read and write**.
3. Subir este código (`git push -u origin main`).
4. En share.streamlit.io: Create app → repo `cuida-plantas` → rama `main` → archivo `app/app.py`.
   En Settings → Secrets pegar:
   ```
   github_token = "github_pat_..."
   github_repo = "FerrerFacundo/cuida-plantas"
   app_password = "..."
   ```
5. Probar: tocar "Regué hoy" en una planta y verificar que aparezca el commit en GitHub.

Streamlit Cloud agrega una carpeta `.devcontainer` al repo: antes de hacer push desde la
PC, hacer `git pull --rebase`.

## En la PC

Doble clic en `abrir_web.bat` (la primera vez instala las dependencias). Sin
`.streamlit/secrets.toml` usa el `data/riego.json` local; con el archivo de secrets usa GitHub.
