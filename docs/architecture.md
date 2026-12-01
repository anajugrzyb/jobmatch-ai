# Arquitetura inicial

Monólito modular: Next.js (UI) → FastAPI (REST) → PostgreSQL (pgvector).

- Backend: módulos de domínio, migrations versionadas e endpoints versionados.
- Frontend: Next.js App Router, Tailwind CSS, TypeScript.
- Desenvolvimento: Docker Compose com rede interna para API/banco.
- Segurança: portas expostas apenas em 127.0.0.1; credenciais de exemplo somente para ambiente local.
- Semanas 2 e 3: perfil profissional local, extração de texto de PDF, importação
  manual e busca de vagas. O MVP local ainda não tem autenticação.
- Semana 4: CLI e REST delegam ao mesmo serviço de matching. O motor determinístico
  persiste avaliações versionadas, e a página de vagas exibe o resultado e aciona
  avaliações explícitas. O pgvector serve ao diagnóstico lexical. Consulte o
  [ADR do motor](architecture/week-4-matching-engine.md) e o
  [desenho de dados](architecture/week-4-matching-data-design.md).
- Sem envio automático: a aprovação humana será obrigatória antes de qualquer candidatura.
