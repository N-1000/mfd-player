# MFD — Music For Devs

Reproductor de música flotante para Windows: una pestaña de vidrio pegada al borde superior de la pantalla, con ondas que se mueven al ritmo de la música. Pensado para gastar poca RAM (~90 MB).

## Uso

Requiere [uv](https://docs.astral.sh/uv/). Las dependencias se instalan solas:

```
uvw run --script burbuja.pyw [carpeta-o-enlace]
```

- **Mouse al borde superior:** baja y muestra las ondas. **Encima:** nombre y botones (anterior, pausa, siguiente).
- **Clic derecho:** abrir carpeta, enlace de YouTube, ver lista, aleatorio, cambiar color, barras u ondas, cerrar.
- **Rueda del mouse:** transparencia. **Espacio / flechas:** pausa / cambiar canción.
- Se esconde sola dejando una franja con las ondas en miniatura. La lista se cierra al sacar el mouse.
- Los ajustes se guardan en `~/.burbuja.json`.

## Notas

- Lee MP3, M4A, FLAC, OGG, OPUS, WAV, AAC y WMA (decodifica con PyAV).
- Los enlaces de YouTube se bajan a una caché temporal (solo queda la canción que suena). Úsalo solo para uso personal y respetando los términos de YouTube.
- Spotify no está soportado: no permite reproducir su audio desde otras apps.
- Probado solo en Windows 11.
