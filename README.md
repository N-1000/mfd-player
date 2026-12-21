# MFD · Music For Devs

Un reproductor de música para Windows que casi no se nota: una pestaña de vidrio pegada al borde superior de la pantalla, con ondas que se mueven al ritmo de lo que suena. Gasta poca RAM (unos 90 MB) y se esconde sola cuando no la necesitas.

## Cómo se ve

| Al acercar el mouse al borde | Con el mouse encima |
|---|---|
| ![Ondas](docs/ondas.png) | ![Controles](docs/controles.png) |

| Escondida: queda una franja con las ondas | Lista de la carpeta |
|---|---|
| ![Escondida](docs/escondida.png) | ![Lista](docs/lista.png) |

## Uso

Necesita [uv](https://docs.astral.sh/uv/); las dependencias se instalan solas la primera vez.

```
uvw run --script burbuja.pyw
uvw run --script burbuja.pyw "C:\Users\tu\Music\Jazz"
uvw run --script burbuja.pyw "https://www.youtube.com/playlist?list=..."
```

(Con `uv run` en lugar de `uvw run` se ve la consola, útil para depurar.)

| Qué haces | Qué pasa |
|---|---|
| Acercas el mouse al borde superior | Baja y muestra las ondas |
| Pones el mouse encima | Nombre de la canción y botones: anterior, pausa, siguiente |
| Clic derecho | Abrir carpeta, enlace de YouTube, ver lista, aleatorio, color, barras u ondas, cerrar |
| Rueda del mouse | Más o menos transparente |
| Espacio · ← · → | Pausa · canción anterior · siguiente |
| Arrastrar | Se desliza a lo largo del borde (no se sale de la pantalla) |

La lista se cierra sola cuando el mouse sale de ella. Los ajustes (carpeta, color, estilo, posición) se guardan en `~/.burbuja.json`.

## Detalles

- Lee MP3, M4A, FLAC, OGG, OPUS, WAV, AAC y WMA; decodifica con PyAV y busca en subcarpetas.
- Mide unos 4 cm de ancho, calculado con el tamaño real de tu pantalla.
- Colores: `humo` (por defecto), `lavanda`, `océano`, `rosa` y `bosque`.
- Con `MFD_ZOOM=2` en el entorno se dibuja al doble de tamaño (así se hicieron las capturas).
- Las ondas se dibujan con numpy y se muestran con una ventana de transparencia por píxel (`UpdateLayeredWindow`), sin librerías gráficas extra.

## Límites

- **YouTube:** cada canción se baja a una caché temporal (solo queda la que suena) usando yt-dlp. Úsalo solo para uso personal y respetando los términos de YouTube. Las listas deben ser públicas u ocultas; no inicia sesión.
- **Spotify:** no está soportado, porque no permite reproducir su audio desde otras aplicaciones.
- Probado solo en Windows 11, con un monitor principal y uno secundario.
