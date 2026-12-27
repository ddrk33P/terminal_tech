# terminal_tech

Terminal gráfico para Linux feito com Python, GTK 3 e VTE. Oferece sessões em abas, fundo com foto ou vídeo, modo escuro e preferências salvas entre aberturas.

## Recursos

- Abra novas abas com Ctrl+Shift+T ou pelo botão de adicionar.
- Copie texto selecionado com Ctrl+C e cole com Ctrl+V. Sem seleção, Ctrl+C envia a interrupção ao processo.
- Escolha uma imagem ou vídeo de fundo e ajuste o modo escuro.
- O vídeo pode ter som opcional.

## Instalação

Em Debian ou Ubuntu, instale os pré-requisitos com `sudo apt install python3-gi gir1.2-gtk-3.0 libvte-2.91-0 ffmpeg`. Em outras distribuições, procure os pacotes equivalentes.

Na pasta do projeto, execute `bash install.sh`. Abra **terminal_tech** no menu de aplicativos ou execute `~/.local/bin/terminal_tech`.

O instalador adiciona arquivos apenas ao perfil do usuário. A associação como terminal padrão depende do ambiente gráfico e deve ser configurada nele.

## Preferências

As opções são salvas em `~/.config/terminal-com-fundo/settings.json`. Os arquivos de mídia permanecem no local escolhido.
