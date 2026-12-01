# Semana 4 — Compatibilidade entre perfil e vaga

O JobMatch AI calcula e salva avaliações no ambiente local. Na página **Vagas**,
clique em **Avaliar compatibilidade** para ver a pontuação, as justificativas e
as lacunas. Se o resultado estiver desatualizado, use **Reavaliar**. A pontuação
é indicativa e exige revisão humana. O matching não envia candidaturas nem
transfere dados do perfil a serviços externos.

## Como a pontuação funciona

O motor `rules-v1`, com configuração `rules-v1.0.0`, avalia habilidades técnicas,
experiência, formação e requisitos obrigatórios. Em cada dimensão aplicável,
divide a soma dos créditos pelo número de critérios extraídos e multiplica por
100. Um critério comprovado recebe 1. A única regra de crédito parcial é para
anos de experiência explícitos e comparáveis: divide-se o tempo comprovado pelo
mínimo pedido, limitado a 1.

As dimensões pontuadas têm o mesmo peso. Dimensões não aplicáveis ou sem evidência
avaliável ficam fora da média. O resultado público é arredondado uma vez para um
inteiro de 0 a 100. A cobertura informa quantas das quatro dimensões foram
pontuadas. Se nenhuma puder ser pontuada, a avaliação retorna erro de critérios
insuficientes.

O motor procura evidência literal em português e inglês, com normalização
mecânica e equivalências ortográficas explícitas. Uma lacuna significa que o
requisito não foi comprovado pelo perfil registrado. Requisitos obrigatórios
aparecem como dimensão e lista explícita de lacunas. A ferramenta não infere
qualificações, tempo de experiência nem elegibilidade. Textos vagos e sinônimos
fora da configuração podem reduzir a cobertura.

## Histórico e diagnóstico vetorial

O PostgreSQL armazena as avaliações com versões do motor, da configuração e do
provedor. Avaliar novamente a mesma identidade devolve a linha existente.
Alterar campos relevantes do perfil, da vaga ou da versão pode produzir uma nova
revisão sem reescrever o histórico. Um resultado antigo aparece como
`stale` quando os dados que deram origem a ele mudaram.

O provedor `local-feature-hash-v1` gera vetores lexicais localmente. A similaridade
é um diagnóstico separado que não comprova competências nem altera a pontuação.
Se o diagnóstico falhar, o aviso acompanha a avaliação relacional.

## Executar e consultar

Na raiz, com Docker Desktop em execução e um `.env` preparado conforme o
[README](../README.md), rode `docker compose -f infra/docker-compose.yml up --build -d`.
O serviço API aplica as migrations na inicialização. Abra **Vagas** em
[localhost:3000/jobs](http://localhost:3000/jobs) e use o perfil local existente.

Para usar a CLI no contêiner da API, substitua os IDs abaixo por IDs locais reais.
O primeiro comando retorna o ID necessário para a consulta e a reavaliação.

```powershell
docker compose -f infra/docker-compose.yml exec api python -m app.cli.match evaluate --profile-id 1 --job-id 2 --format json
docker compose -f infra/docker-compose.yml exec api python -m app.cli.match get --evaluation-id 3 --format json
docker compose -f infra/docker-compose.yml exec api python -m app.cli.match list --profile-id 1 --job-id 2 --format json
docker compose -f infra/docker-compose.yml exec api python -m app.cli.match re-evaluate --evaluation-id 3 --format json
```

Códigos de saída da CLI: `0` sucesso, `2` argumentos inválidos, `3` recurso
ausente, `4` critérios insuficientes e `5` falha de operação. Em modo JSON,
a saída bem-sucedida vai para stdout e os erros vão para stderr.

A [documentação OpenAPI local](http://localhost:8000/docs) descreve as quatro
operações REST sob `/api/v1/matches/evaluations`. Os POSTs criam ou reutilizam
uma avaliação com `201` ou `200`, respectivamente. Os GETs consultam um ID ou
listam avaliações por perfil, com filtro opcional de vaga e paginação.
`404` indica recurso ausente, `422` indica entrada inválida ou insuficiente e
`503` indica indisponibilidade da persistência.

## Privacidade e limitações

Use apenas no ambiente local. O MVP não possui autenticação ou isolamento
multiusuário. Trechos curtos de evidência podem ficar no histórico local e devem
ser tratados como dados do perfil. Os logs de matching usam metadados
operacionais e não devem conter trechos, e-mail ou textos integrais. A importação
de oportunidades continua sendo uma ação separada que consulta fontes públicas.

Se a interface indicar indisponibilidade, confira os serviços com
`docker compose -f infra/docker-compose.yml ps` e abra
[a rota de readiness](http://localhost:8000/api/v1/ready). Se o perfil estiver
ausente, salve-o na página inicial. Se a cobertura estiver baixa, verifique quais
requisitos a vaga declara explicitamente antes de interpretar o resultado.

Veja as [decisões de arquitetura](architecture/week-4-matching-engine.md) e o
[modelo de persistência](architecture/week-4-matching-data-design.md).

## Testar com PostgreSQL 17 e pgvector

Abra um PowerShell dedicado na pasta `apps/api` e instale as dependências de
desenvolvimento com `python -m pip install -e '.[dev]'`. Crie um contêiner
descartável com porta local dinâmica. Use apenas os dados sintéticos dos testes.
Se já existir um contêiner com esse nome, escolha outro nome para esta execução.

```powershell
$jobMatchTestContainer = 'jobmatch-week4-pgtest'
docker run --rm --detach --name $jobMatchTestContainer -p 127.0.0.1::5432 -e POSTGRES_USER=jobmatch_test -e POSTGRES_PASSWORD=jobmatch_ephemeral_test -e POSTGRES_DB=jobmatch_test pgvector/pgvector:pg17
```

Espere `docker exec $jobMatchTestContainer pg_isready -h 127.0.0.1 -U jobmatch_test -d jobmatch_test`
indicar que o servidor aceita conexões. Depois configure as URLs **só nesse
terminal** e rode a suíte.

```powershell
$jobMatchTestPort = (docker port $jobMatchTestContainer 5432/tcp).Split(':')[-1]
if ($LASTEXITCODE -ne 0 -or $jobMatchTestPort -notmatch '^\d+$') { throw 'Porta de teste indisponível.' }
$env:TEST_DATABASE_URL = "postgresql+psycopg://jobmatch_test:jobmatch_ephemeral_test@127.0.0.1:${jobMatchTestPort}/jobmatch_test"
$env:DATABASE_URL = $env:TEST_DATABASE_URL
python -m alembic upgrade head
python -m alembic downgrade 0003
python -m alembic upgrade head
python -m ruff check app tests
python -m pytest -q
docker stop $jobMatchTestContainer
```

Feche o terminal após o teste para descartar as variáveis. Sem `TEST_DATABASE_URL`,
os testes que exigem PostgreSQL são pulados. Nunca aponte essa variável para uma
base de perfil ou vagas em uso. Os testes de frontend usam respostas locais
simuladas e podem ser executados com os comandos do README.

O downgrade até `0003` remove o histórico de avaliações. A extensão `vector`
e as tabelas de perfil e vagas permanecem. Execute esse ciclo somente no banco
descartável.

## Acompanhamento de dependências

O [gate de QA da interface](qa/gates/4.5-explainable-ui.yml) registra os advisories
de Next.js/PostCSS encontrados na auditoria de produção. A correção automatizada
indicada naquele momento envolvia uma atualização major do Next.js. O mantenedor
do frontend deve validar a correção compatível e repetir os testes e o build antes
de alterar o lockfile. Preserve o uso local enquanto essa avaliação estiver
pendente. O mesmo gate registra o aviso da API CJS do Vite, restrito ao ambiente
de testes. No backend, o mantenedor deve acompanhar os avisos de compatibilidade
AnyIO/pytest e Starlette/httpx antes de atualizar essas dependências.
