# M3.3 / Etapa 1 — painel interno de reconstrução

O painel é uma base visual independente do aplicativo, exclusivamente de
consulta. Exibe a fotografia do SCORE existente, não executa o pipeline e
não contém reprodução, edição, síntese ou nova transcrição.

## Abrir e usar

Abra `validation/m3_3_stage1/painel.html` em um navegador moderno. O arquivo
é autossuficiente: não precisa instalar dependências, iniciar servidor ou
estar conectado à internet. Se o navegador do sistema bloquear a abertura
pela rede, use a prévia local disponibilizada nesta sessão do Codex.

1. A janela inicial mostra compassos 1–4, com baixo, bumbo, caixa e chimbal
   na mesma régua musical.
2. Use as setas, “Ir ao compasso”, a quantidade de compassos ou o zoom.
   Um salto perto do fim ajusta a janela para mostrar o último trecho completo
   possível: com quatro compassos, o final é 19–22.
3. Clique numa barra, losango ou pausa. O painel lateral mostra o evento
   selecionado e permite expandir evidências, alternativas e registro completo.
4. “Consultar todos os 375 eventos” oferece busca por identificador/nota e
   filtro por trilha. Selecionar um item leva ao compasso correspondente.
5. Os controles e eventos usam foco de teclado; Enter/Espaço selecionam botões.
   Na tela estreita, as trilhas rolam juntas e os detalhes aparecem abaixo.

As notas são identificadas por nomes em português (Lá1, Ré2 etc.). A posição
vertical apenas separa eventos sobrepostos; não é uma escala de alturas.
Posição e comprimento horizontais representam tempo musical e duração notada.

## Evidência e incerteza

- Azul / violeta contínuo: observado. Âmbar tracejado: inferido. Rosa pontilhado:
  incerto. A seleção também informa essas categorias por texto.
- Losango: ataque ou evento sem duração notada afirmada. Sua largura é apenas
  um alvo de seleção, não duração sonora. OBSERVED_UNKNOWN e EXPORT_FILL nunca
  viram duração observada; export_fill_divisions não é usado para alongar ataques.
- Barras hachuradas: pausas existentes no SCORE, com sua própria evidência.
  Espaços vazios não são transformados em pausas.
- Setas nas extremidades indicam continuação na janela ou ligadura registrada.
  Segmentos ligados mantêm seus identificadores independentes, sem fusão.
- Confiança ausente aparece como “Não quantificada”, com a razão original.
  Não é inventada uma probabilidade. Nomes legíveis de bases de duração não
  substituem os valores originais, disponíveis no registro completo.
- Ao navegar para fora do evento selecionado, a seleção é limpa. Zoom mantém
  a seleção, e notas sustentadas que ainda interceptam a janela continuam nela.

Mapas, contexto, limitações e SCORE original completo estão em “Sobre esta
partitura e seus limites”. O texto JSON original é mantido integralmente;
o SHA-256 identifica a fonte usada na geração.

## Integração e limites

`rebuilder/score_workspace.py` é o ponto de entrada independente. Não chama
`rebuilder.__main__` ou `pipeline.py`. O adaptador `score_workspace_view.py`
usa o relógio musical existente somente para consulta, com objetos novos.
SCORE original é copiado, e o payload de apresentação fica congelado no navegador.

As quatro vozes atuais são ordenadas explicitamente; vozes adicionais viram
novas trilhas, em vez de serem descartadas. A identidade é a combinação
parte/voz/evento. Identidade duplicada na mesma voz e posições inválidas são
rejeitadas, sem correção ou normalização silenciosa dos dados.

Não existe sincronização automática com mudanças posteriores do arquivo de
origem. Para gerar outra fotografia, execute a partir da raiz do repositório,
usando um destino novo:

```powershell
& 'C:\Instrumental-Rebuilder-Env\.venv\Scripts\python.exe' -B -m rebuilder.score_workspace validation/m3_1/score.json painel_novo.html
```

A geração usa criação exclusiva e recusa qualquer arquivo de destino já
existente. Os módulos dependem apenas da biblioteca padrão e do módulo
`score_time` já existente; nenhuma dependência foi instalada.

## Testes e auditoria

- Testes Python: `tests/test_score_workspace.py`.
- Testes reais de navegador: `tests/score_workspace_browser.cjs`, com Edge e
  Playwright já instalados. O harness inicia um servidor temporário que serve
  somente os HTMLs de teste e fecha ao terminar.
- Para repetir o navegador, informe o módulo Playwright existente em
  `IR_PLAYWRIGHT_MODULE` e use um diretório de resultados novo:

```powershell
$env:IR_PLAYWRIGHT_MODULE='C:/Users/cics1/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'
& 'C:\Users\cics1\.cache\codex-runtimes\codex-primary-runtime\dependencies\node\bin\node.exe' tests/score_workspace_browser.cjs validation/m3_3_stage1/painel.html resultados_novos validation/m3_3_stage1/browser_fixture.html
```

`browser_fixture.html` é uma fixture sintética isolada para testar sustentação
entre janelas, duração desconhecida e texto hostil. Não é a partitura do usuário
e não alimenta o painel real.

Resultados, capturas, hashes e parecer independente estão em
`validation/m3_3_stage1/RELATORIO.md`. Não houve promoção musical, commit,
alteração do modelo SCORE ou do detector M3.2. As próximas etapas dependem
de autorização específica.
