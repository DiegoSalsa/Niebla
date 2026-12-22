# Arranque de Niebla

## Niebla Boot (GRUB)

![Vista de Niebla Boot en GRUB, con Fedora seleccionado a la izquierda y Windows a la derecha](media/gallery/boot.webp)

Niebla Boot presenta dos tarjetas, con Fedora a la izquierda, Windows 11 a la derecha y un inicio automático de Fedora al cabo de 10 segundos. Usa ↑ y ↓ para cambiar de tarjeta e Intro para iniciarla. Las teclas F y W permiten iniciar directamente cada sistema. Pulsa R para abrir el menú de recuperación con todos los kernels instalados, la entrada de rescate de Fedora y la configuración UEFI. Esc regresa al selector.

El diseño reutiliza el símbolo, la tipografía Cantarell y los colores ciruela de Plymouth. La resolución preferida es 1280×720, con 1024×768 y el modo detectado por GRUB como alternativas. La captura corresponde a una prueba del tema con GRUB en una máquina virtual UEFI.

En Fedora x86_64 con UEFI, Secure Boot y una instalación BLS con `/boot` ext4, comprueba primero el estado de ambos sistemas desde una terminal:

```bash
sudo ./boot/grub/manage.sh inspect
```

Para preparar y previsualizar el tema sin privilegios, se necesitan Python con Pillow, Cantarell y `fedora-logos`. Las tarjetas y las instrucciones se rasterizan con Cantarell; la cuenta atrás y el texto dinámico usan Unifont incluido en el GRUB firmado de Fedora.

```bash
staging="$(mktemp -d)"
python3 boot/grub/generate.py "$staging/theme" --preview "$staging/vista.png"
```

La aplicación necesita privilegios de administrador. El instalador comprueba Secure Boot, las entradas UEFI existentes, las particiones EFI, el cargador de Windows y las entradas BLS, incluido el rescate. Guarda una copia privada de `/etc/default/grub`, `grub.cfg`, `grubenv`, BLS, la carpeta EFI de Fedora, el orden UEFI y la suma de comprobación del cargador de Windows antes de aplicar. Después genera una configuración candidata, verifica su sintaxis, las entradas y la integridad de los archivos de arranque existentes. Si falla, restaura la configuración respaldada.

```bash
sudo ./boot/grub/manage.sh apply
```

El instalador usa los generadores de Fedora para detectar los kernels dinámicamente, también cuando se actualizan. La entrada de Windows usa su ESP y cargador originales por UUID; el script da prioridad a la entrada existente de shim de Fedora en el orden UEFI. La configuración de GRUB está en `/boot/grub2/grub.cfg`; el stub, los binarios EFI, las particiones y el Plymouth instalado se conservan. Secure Boot sigue activo. El procedimiento de arranque con una sola selección excepcional de Fedora mantiene disponible el menú BLS nativo.

Conserva la ruta de respaldo que imprime la aplicación. Para restaurarla, utiliza:

```bash
sudo ./boot/grub/manage.sh revert /var/backups/niebla/grub.RUTA_EXACTA
```

La reversión comprueba la configuración guardada y si hubo modificaciones posteriores en GRUB o en el orden UEFI. También crea una copia del estado anterior a revertir. El menú UEFI del equipo mantiene las entradas originales de Fedora y Windows Boot Manager y permite elegir cualquiera ante un problema. Guarda tu trabajo antes de reiniciar y comprueba el tiempo de espera, el inicio de Fedora, el menú R y el arranque de Windows. En equipos con BitLocker, Microsoft puede solicitar la clave de recuperación si su política detecta cambios en la secuencia de arranque. [Documentación de BitLocker](https://learn.microsoft.com/en-us/windows/security/operating-system-security/data-protection/bitlocker/faq)

### Si el selector solo aparece al elegir Fedora en el menú del firmware

Comprueba el orden después de reiniciar con `efibootmgr`. Algunas placas gestionan además la prioridad de los discos desde su BIOS y pueden volver a poner Windows Boot Manager primero, aunque el instalador haya cambiado `BootOrder` correctamente.

En MSI con Click BIOS 5 (por ejemplo, PRO H610M-G DDR4), entra en la BIOS con Supr (Delete) al encender, activa el modo avanzado con F7 si es necesario y abre **Settings → Boot**. En las prioridades fijas elige **UEFI Hard Disk**; en **UEFI Hard Disk Drive BBS Priorities**, selecciona **Fedora** como primera opción y conserva Windows Boot Manager como segunda. Guarda con F10. En el siguiente encendido, la placa debe ejecutar directamente el shim de Fedora y mostrar Niebla Boot. [Guía oficial de MSI](https://www.msi.com/support/technical_details/MB_Boot_Priority)

## Plymouth y Plasma Login Manager

En Fedora 45 con Plasma Login Manager, prepara los recursos desde una sesión de usuario. El directorio debe ser privado y nuevo.

```bash
staging="$(mktemp -d)"
./boot/preparar.sh "$staging"
```

Observa el GIF generado en el directorio de preparación. Para aplicar, verifica que usas el kernel Fedora que quieres personalizar y que tienes espacio libre en `/boot`. El procedimiento privilegiado conserva la imagen de inicio y la configuración anteriores, construye una imagen candidata y la comprueba con `lsinitrd` antes de cambiarla. Opera sobre el kernel en ejecución.

```bash
sudo "$staging/aplicar.sh"
```

Para recuperar, usa `sudo "$staging/revertir.sh"` con la ruta del respaldo si hay más de una máquina o fecha de interés. El script valida el archivo guardado y conserva una copia adicional del estado que reemplaza. La siguiente sesión de acceso usa Plasma Login Manager. Este procedimiento de Plymouth y acceso se aplica de forma independiente a Niebla Boot.

### Corregir el fondo de acceso en una instalación existente

Si el inicio de sesión aún muestra el paisaje de Fedora y `/usr/share/wallpapers/Niebla-acceso.jpg` ya está instalado, aplica el fondo de Niebla desde una terminal:

```bash
sudo ./boot/acceso.sh apply
```

El ajuste se guarda en `/etc/plasmalogin.conf`, donde tiene prioridad sobre el fondo predeterminado de Fedora. Conserva las demás opciones del gestor y se ve la próxima vez que se abra la pantalla de acceso. Para restaurarlo, ejecuta `sudo ./boot/acceso.sh revert RUTA_DEL_RESPALDO` con la ruta que imprimió la aplicación. Si también vas a revertir una instalación anterior de Plymouth y Plasma Login Manager, restaura primero este ajuste independiente.

## Kernel actualizado

Si el kernel con el que arranca Fedora ya tenía el initramfs creado antes de instalar Niebla, prepara solamente ese initramfs. Hace su propia copia y valida los fotogramas del tema antes de sustituirlo.

```bash
sudo ./boot/aplicar-kernel.sh "$(uname -r)"
sudo ./boot/revertir-kernel.sh RUTA_EXACTA_DE_LA_COPIA
```

La segunda orden es la reversión independiente de ese kernel. Úsala únicamente si quieres restaurar su imagen anterior. La animación se verá al arrancar con una imagen que ya contenga el tema.
