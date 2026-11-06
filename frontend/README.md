# CondoHub — Frontend

App web (mobile first) do módulo de **reserva de áreas comuns**, feito a partir do design "CondoHub - Acesso à Reserva" e ligado à API em `api/`.

HTML, CSS e JavaScript puros (módulos ES): não precisa de Node, `npm install` nem build. Basta servir a pasta `frontend/` por HTTP.

## Telas

| Rota | Tela do design |
|---|---|
| `#/` | Início — acesso à reserva |
| `#/areas` | Áreas comuns — seleção |
| `#/reservar/{área}` | Data e horário (por horário) ou Data — dia inteiro |
| `#/reservar/{área}/regras` | Aceite das regras |
| `#/confirmar` | Confirmar reserva (resumo, envio, sucesso e erros por `code`) |
| `#/reservas` | Minhas reservas |
| `#/reservas/{id}` | Detalhes da reserva (editar e cancelar) |
| `#/admin/areas` | Admin — gerenciar áreas e aprovar/recusar solicitações |
| `#/admin/areas/{id}` | Admin — editar área e regras (`nova` cadastra uma área) |
| `#/notificacoes` | Notificações do usuário |
| `#/perfil` | Troca do usuário simulado (`X-User-Id`) e da conexão com a API |

## Como rodar

1. Suba a API (veja o README da raiz): `uv run uvicorn app.main:app --reload --port 8000`
2. Sirva esta pasta, por exemplo:

```bash
cd frontend
python3 -m http.server 5173
```

3. Abra http://localhost:5173

A API já libera CORS para qualquer origem, então o front pode rodar em outra porta.

### Sem API: dados de demonstração

Abra http://localhost:5173/?mock=1 (ou ligue **Dados de demonstração** em Perfil). O app passa a usar uma API simulada no navegador (`src/mock.js`), com as mesmas rotas, regras e códigos de erro da API real e os dados de `db/02_seed.sql` e `db/03_demo.sql`. Os dados ficam na aba até ela ser fechada; Perfil › **Restaurar dados de demonstração** volta ao estado inicial.

## Configuração

Padrões em `src/config.js`, que podem ser trocados na tela Perfil ou pela URL:

| Parâmetro | Padrão |
|---|---|
| `?api=` | `http://localhost:8000` |
| `?user=` | `aaaaaaaa-0000-0000-0000-000000000001` (Aline Costa) |
| `?condominium=` | `11111111-1111-1111-1111-111111111111` |
| `?mock=1` | desligado |

Para testar a área do administrador, escolha **Roberto Mendes** (síndico) em Perfil. **Paula Rocha** tem pendência financeira e mostra o erro `pending_dues`.

## Estrutura

```
frontend/
├── index.html
├── styles.css          tokens e componentes visuais do design
└── src/
    ├── main.js         roteador por hash
    ├── api.js          cliente da API (X-User-Id, erros {code, message})
    ├── mock.js         API simulada para o modo demonstração
    ├── config.js       endereço da API, condomínio e usuário
    ├── draft.js        reserva em andamento (sessionStorage)
    ├── format.js       datas em pt-BR no fuso do condomínio
    ├── html.js         template de HTML com escape automático
    ├── icons.js        ícones de traço do design
    ├── ui.js           peças compartilhadas (cabeçalho, estados, menu)
    └── views/          uma tela por arquivo
```
