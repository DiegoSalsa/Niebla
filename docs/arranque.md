# Arranque de Niebla

En Fedora 45 con Plasma Login Manager, prepara los recursos desde una sesión de usuario. El directorio debe ser privado y nuevo.

```bash
staging="$(mktemp -d)"
./boot/preparar.sh "$staging"
```

Observa el GIF generado en el directorio de preparación. Para aplicar, verifica que usas el kernel Fedora que quieres personalizar y que tienes espacio libre en `/boot`. El procedimiento privilegiado conserva la imagen de inicio y la configuración anteriores, construye una imagen candidata y la comprueba con `lsinitrd` antes de cambiarla. Opera sobre el kernel en ejecución.

```bash
sudo "$staging/aplicar.sh"
```

Para recuperar, usa `sudo "$staging/revertir.sh"` con la ruta del respaldo si hay más de una máquina o fecha de interés. El script valida el archivo guardado y conserva una copia adicional del estado que reemplaza. La siguiente sesión de acceso usa Plasma Login Manager. Los apartados de cifrado, cargador de arranque y particiones quedan fuera de este procedimiento.

## Kernel actualizado

Si el kernel con el que arranca Fedora ya tenía el initramfs creado antes de instalar Niebla, prepara solamente ese initramfs. Hace su propia copia y valida los fotogramas del tema antes de sustituirlo.

```bash
sudo ./boot/aplicar-kernel.sh "$(uname -r)"
sudo ./boot/revertir-kernel.sh RUTA_EXACTA_DE_LA_COPIA
```

La segunda orden es la reversión independiente de ese kernel. Úsala únicamente si quieres restaurar su imagen anterior. La animación se verá al arrancar con una imagen que ya contenga el tema.
