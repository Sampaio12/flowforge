# FlowForge (Português)

**Motor local de automação de workflows em Python puro — execução em DAG, retries com backoff, timeout por tarefa, templates, histórico em SQLite e dashboard web somente-leitura. Zero dependências: só a biblioteca padrão.**

Defina um workflow em JSON (ou TOML), rode um comando, e o FlowForge executa as tarefas como um grafo dirigido acíclico: cada tarefa começa assim que suas dependências terminam com sucesso, tarefas independentes rodam em paralelo, tarefas instáveis tentam de novo, e cada execução fica registrada para consulta no CLI ou no dashboard.

## Recursos

- **Execução em DAG** com validação (dependência desconhecida, duplicidade e ciclo são rejeitados) e paralelismo até `max_workers`
- **8 tipos de tarefa** — `shell` (só lista de argumentos, **nunca** string de shell), `http`, `write_file`, `copy_file`, `assert_file`, `echo`, `sleep`, `fail`
- **Retries com backoff exponencial** e **timeout em toda tarefa**
- **Templates** — `{{ variavel }}` e `{{ tasks.<id>.output }}` passam dados entre tarefas; variável desconhecida gera erro imediato
- **Tarefas condicionais** com `"when": "MODO=prod"` e **`allow_failure`** para passos opcionais
- **Histórico em SQLite**, dashboard local e CLI com códigos de saída limpos (0/1/2) para cron e CI

## Início rápido

```bash
python3 -m flowforge init workflow.json
python3 -m flowforge validate workflow.json
python3 -m flowforge run workflow.json
python3 -m flowforge runs
python3 -m flowforge serve   # http://127.0.0.1:8765/
```

Testes: `python3 -m pytest tests/ -q` (26 testes).

## Segurança

- Tarefas `shell` usam lista de argumentos com `shell=False` — sem injeção de operadores de shell.
- Arquivo de workflow é código: só execute os que você escreveu ou revisou.
- O dashboard escuta só em `127.0.0.1` e é somente-leitura.

## Licença

MIT — autor: Marcelo Sampaio. Versão completa em inglês: [README.md](README.md).
