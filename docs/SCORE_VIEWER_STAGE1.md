# Visualização SCORE — etapa 1

Implementada em 15/10/2026, exclusivamente para leitura de uma partitura
SCORE-0.1 existente. Harmonix Studio serviu como referência de interface;
o código deste visualizador foi escrito para o contrato existente do Rebuilder.

## Abrir a partitura

Abra `validation/m3_1/score_viewer_stage1.html` em um navegador. O documento é
autossuficiente e funciona sem servidor, conexão externa ou instalação.
Os links iniciais levam diretamente às quatro vozes. Cada compasso contém
a pauta, a harmonia/andamento iniciados ali e os detalhes completos dos eventos.
Em telas estreitas, deslize horizontalmente dentro da pauta.

O documento exibe a fotografia do SCORE existente no momento da geração,
não um acompanhamento ao vivo. Seu SHA-256 identifica o JSON de origem.

Para gerar outra visualização, a partir da raiz do repositório:

```powershell
& 'C:\Instrumental-Rebuilder-Env\.venv\Scripts\python.exe' -B -m rebuilder.score_viewer validation/m3_1/score.json caminho_novo.html
```

O destino deve ser novo: a geração recusa sobrescrever qualquer arquivo,
inclusive a própria entrada. A biblioteca utiliza somente a biblioteca padrão
Python; o ambiente acima já existia e não recebeu instalações.

## Semântica da visualização

- Pautas separadas por voz, sem agregação ou descarte de eventos.
- Posição horizontal proporcional às divisões musicais, independente dos
  segundos de referência. Anacruse e compasso final parcial usam valores
  declarados, nunca durações inventadas.
- Azul identifica OBSERVED; âmbar INFERRED; vermelho UNCERTAIN.
- Clave é uma escolha de apresentação explicitamente indicada, sem escrever
  qualquer alteração no SCORE. Acidentes são mostrados explicitamente.
- Ataques sem duração notada usam × e “duração ?”. OBSERVED_UNKNOWN e
  EXPORT_FILL nunca viram duração de nota observada; export_fill_divisions
  permanece apenas no detalhe original.
- Pausas têm símbolo genérico e duração numérica explícita. Tuplets e
  durações racionais são identificados por rótulos; ligaduras são indicadas
  nos extremos. Esta é notação simplificada, não uma edição de gravura.
- Eventos auxiliares e campos sem símbolo específico permanecem nos detalhes.
  Metadados, mapas, referências, alternativas, confiança, técnicas e proveniência
  são preservados. O painel final contém o JSON completo, semanticamente idêntico
  à entrada; não é uma conversão por MusicXML.

Não há áudio, controle de transporte, playhead, edição, Gemini ou gravação
do SCORE. O modelo e o detector M3.2 não são importados nem modificados.

## Validação e auditoria

- 11 testes novos: `tests/test_score_viewer_stage1.py`.
- Suíte existente mais testes novos: 1.134 executados, zero falhas, zero erros,
  três skips de testes de ausência porque os assets externos estão presentes.
- Um teste existente que renderiza áudio teve somente seu diretório de saída
  redirecionado em memória para TemporaryDirectory, evitando sobrescrever
  `validation/m2r9_1/translated_mapping_render.wav`. Seus asserts foram mantidos.
  Nenhum arquivo de teste preexistente foi editado.
- Navegador Edge em desktop e largura 390 px: 88 SVG, 375 eventos, zero scripts,
  zero recursos externos e largura do documento igual à viewport no celular.
- Escape de HTML e CSP restritiva; nenhuma dependência JavaScript.
- Auditoria por agente separado, somente leitura, em
  `validation/score_viewer_stage1/independent_audit.md`.
- Evidência de preservação, log da suíte e capturas ficam na mesma pasta.

A auditoria não substitui a avaliação visual humana da notação simplificada.
Segunda etapa (acompanhamento da reprodução) e terceira (edição) não foram
implementadas e dependem de autorização posterior.
