# REMUSIC / Instrumental Rebuilder

Snapshot público para auditoria. Contém o código do REMUSIC, ferramentas de análise e reconstrução instrumental, interface local e documentação técnica. Este repositório tem um único commit inicial e não replica o histórico privado.

## Execução no Windows

Na instalação local configurada, execute:

```powershell
.\personal_app\Iniciar.cmd
```

O launcher abre a interface PowerShell e usa o backend Python. A geração depende do ambiente local ACE-Step 1.5 e dos pesos obtidos separadamente; o fluxo opcional Playback Fiel usa Demucs. Alguns caminhos da instalação original permanecem no código. Revise esses caminhos e configure as dependências localmente antes de executar. Este snapshot é para revisão de código, não um instalador completo nem uma promessa de execução ou de que todas as provas antigas possam ser reproduzidas sem as mídias.

## O que não acompanha o snapshot

Foram excluídos áudios de referência e gerados, entradas musicais, provas pessoais e letras, resultados, backups, logs, caches, modelos/pesos, ambientes virtuais, dependências baixadas, binários e credenciais. Manifestos de dependências e regras musicais em JSON são texto necessário à compreensão do código. O repositório original e o diretório histórico protegido não foram copiados.
