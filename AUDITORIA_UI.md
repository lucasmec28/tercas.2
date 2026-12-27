# Auditoria da interface – dezembro de 2026

## Defeito reproduzido

No commit publicado `cf821d9` (Streamlit 1.67.0), selecionar carga por área,
informar Q = 0,71 kN/m² e faixa de 1,8 m, calcular e escolher outro perfil
produzia Q linear = 1,278 kN/m corretamente, porém a interface voltava para
"Linear (kN/m)" e deixava de exibir a faixa de 1,8 m. Causa: `replace_project`
incrementava a revisão global de chaves dos widgets, enquanto a unidade e
as faixas tributárias só existiam nesses widgets com valores iniciais
fixos (linear, 1 m). O modo de apresentação e as intensidades não tinham
uma fonte de estado independente do perfil.

## Implementação

- Estado de apresentação das ações persistido separadamente do projeto de
  cálculo. Alterações de seção preservam unidade, faixa principal e
  faixas específicas de Q/vento e as intensidades. O motor recebe somente
  valores lineares em kN/m, como antes. Mudança de faixa conserva intensidade
  por área e recalcula a carga linear. Alternância de unidade conserva carga
  linear e não a multiplica duplamente.
- Entradas numéricas com vírgula brasileira; ponto decimal simples aceito e
  normalizado. Sem separadores de milhar; ambiguidades, campos vazios quando
  obrigatórios, números não finitos e violações de limites bloqueiam cálculo
  e relatório. Campos opcionais vazios permanecem nulos. O arredondamento
  visual de valores iniciais não arredonda o número utilizado no cálculo.
- JSON de entrada mantém todos os campos existentes da versão 6 e admite
  extensão opcional `interface_acoes` (unidade e faixas), removida e validada
  na importação antes de entregar o projeto ao motor. Entradas das versões
  anteriores continuam aceitas. Ao usar as opções de área, há também um
  download JSON linear antigo, estritamente compatível com o motor e
  versões anteriores. O JSON de saída do motor não muda.
- Guia de lote por família, altura, espessura e texto. Usa todos os 258
  registros reais (127 U, 131 Ue) e o mesmo motor de verificação. Retém somente
  resumo de situação, utilização, massa, governante, pendências, exclusões e
  erros. Nenhum documento Word/HTML ou serialização de relatório é gerado no
  lote; a trilha interna normal do motor é descartada. Ao selecionar uma
  linha (ou perfil na lista) e abrir o perfil, a guia Resultados é ativada e
  apenas aquele caso é calculado para a memória e os downloads. Alterar
  premissas compartilhadas ou filtros invalida resultados de lote anteriores.
- Dados específicos de uma seção (críticos manuais, Ndist, An e Ct) são
  limpos ao aplicar um perfil de lote, com aviso de pendência conforme o
  próprio motor. Não são apresentados como verificados por aproximação.
  Os campos de carregamentos já combinados permanecem como informados.

O arquivo `tercas_runtime.zip` e o motor normativo não foram alterados.

## Verificação reproduzível

Python 3.12 e dependências de `requirements.txt`, incluindo Streamlit 1.67.0:

```bash
python -m unittest discover -s tests -v
```

Testes usam `streamlit.testing.v1.AppTest` na entrada `app.py`, com
interações nos widgets reais, importação no file_uploader e verificação dos
bytes efetivamente disponibilizados pelos botões de download. Incluem o
fluxo de troca de seção com faixas de 1,8 / 2,3 / 1,4 m e forças não nulas,
conversões repetidas, entradas assinadas no modo combinado, inputs inválidos,
seleção de linha do lote, perfil individual exatamente igual ao resumo,
JSON canônico/estendido, DOCX íntegro e aberto pelo `python-docx`, HTML e
rejeição de resultados desatualizados. Também executam o motor real para
todo o catálogo.

Limitação: tentou-se um teste adicional em Chromium visual nesta máquina,
mas o navegador binário local estava ausente, o download de um executável
alternativo devolveu HTTP 403 e o navegador remoto não alcançou a porta
local isolada. Não se declara homologação visual nem publicação no Streamlit
Community Cloud; os testes automatizados de interface e de downloads usam
os widgets e código da entrada real, sem alterar o app público.
