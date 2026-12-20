# UZAR 1 — estimativas e posição autorizada
Esta revisão evolui a cópia UZAR_1_controles_operacionais.zip. O pacote anterior está preservado.

## Executar
Python 3.10 ou superior, sem dependências externas. Execute `python app.py`, acesse http://localhost:8000. A central fica em http://localhost:8000/admin, sem link na página pública. Configure UZAR_ADMIN_EMAIL e UZAR_ADMIN_PASSWORD (mínimo 14 caracteres) no ambiente antes de iniciar; não há credencial administrativa padrão. Use apenas contas e dados fictícios.
`python test_http.py` inicia um servidor local e verifica o fluxo com sessões HTTP e banco temporário; o teste passou.

## Novidades
- Cálculo de distância em linha reta (Haversine), cotação temporária de 15 minutos, vinculada ao usuário, categoria e endereços; uso único. Tarifas provisórias escolhidas para validação: carro base R$ 5 + R$ 2/km, mínimo R$ 10; moto base R$ 4 + R$ 1,45/km, mínimo R$ 6. Não representam política comercial aprovada ou distância viária.
- Localização do navegador com autorização: preenche coordenadas da origem. O destino requer coordenadas informadas; não há geocodificação por endereço nem mapa.
- Motorista pode compartilhar a posição atual durante a corrida aceita/em andamento; somente passageiro e motorista da corrida podem consultar. A posição é apagada ao concluir. Não há rastreamento contínuo ou em segundo plano.
- Compartilhamento de SOS manual pelo menu do dispositivo (quando disponível); o usuário escolhe o destinatário e confirma o envio no outro aplicativo. Não há notificação automática.
- Teste HTTP local cobre cálculo, preço confirmado pelo servidor, cotação de uso único, restrições de GPS, expiração por estado da corrida, além dos controles anteriores. JavaScript passou na verificação sintática, mas navegador e GPS físico não foram validados.

## Implementado nas revisões
- Três escolhas de perfil, cadastro/acesso e edição de dados.
- Dados de veículo e revisão manual do condutor (pendente, aprovado, recusado); mudança do veículo exige nova aprovação.
- Motorista sem aprovação não vê nem aceita solicitações novas.
- Central separada com login próprio, consulta, aprovação/recusa, bloqueio/desbloqueio e registro de ações administrativas.
- Até cinco contatos de emergência; SOS interno com localização opcional autorizada pelo navegador, consulta manual e resolução do alerta na central.
- Corridas, aceite, início e conclusão preservados. Pagamento online fica desativado por padrão.

## Limites
É uma base funcional para validação local, não um sistema comercial completo. Geocodificação e roteamento viário, mapas, tarifas dinâmicas definitivas, rastreamento contínuo, verificação oficial de veículo/CNH e documentos, alertas automáticos externos à família e serviços de emergência, chat, monitoramento, seguro, webhooks e repasse financeiro não foram implementados nesta revisão. O SOS não aciona polícia, ambulância, bombeiros ou contatos automaticamente. Os cadastros não passam por validação documental. A tarifação é provisória. O servidor HTTP é de desenvolvimento, sessões em memória, SQLite local, sem proteção operacional completa ou garantias de disponibilidade; não use dados reais. A interface HTML foi verificada quanto à sintaxe JavaScript quando Node está disponível, mas não foi testada num navegador real.
Não configure UZAR_ENABLE_PAYMENTS=1 nem MP_ACCESS_TOKEN nesta versão. O código financeiro existente não comprova recebimento nem repasse.

## Hospedagem
`render.yaml` contém configuração proposta de instância gratuita para validação, sem credenciais. Ainda não foi aplicado. É necessário confirmar o repositório, acessar o Render, implantar, configurar banco durável e segredos, revisar segurança e testar no ambiente remoto. O plano gratuito não é adequado para preservar dados locais comerciais. A publicação definitiva e as integrações reais não estão validadas.

## Preparação financeira adicional
`finance.py` contém funções locais de conferência de valor, moeda, referência e status de pagamento, e cálculo de comissão em pontos-base e saldo do motorista. `python test_finance.py` valida casos positivos e negativos. A taxa de 20% usada no teste é apenas exemplo, não política comercial. Essas funções ainda não estão ligadas ao checkout ou a uma API real. O checkout permanece bloqueado para uso comercial; falta autenticação do webhook, consulta autenticada ao provedor, idempotência persistente, cadastro OAuth de recebedores, definição de comissão e taxas, conciliação e testes sandbox. Nenhum pagamento ou repasse foi realizado.

Atualização: testes HTTP e financeiros locais aprovados; rota /health verifica acesso ao banco e configuração de publicação aponta para ela. Publicação externa, chat, alertas externos e pagamentos reais ainda não validados.

Chat interno: mensagens persistentes por corrida ativa, acesso restrito aos participantes, atualização manual. Teste HTTP local de envio, leitura, bloqueio de terceiros e encerramento aprovado. Retenção de mensagens e validação visual em produção ainda pendentes.

## Retomada Railway e integração de teste
O pacote contém configuração Railway, dependências e adaptador Checkout Pro Orders. Checkout de teste requer UZAR_MP_TEST=1 e MP_ACCESS_TOKEN com prefixo TEST-; não inserir segredo no ZIP ou no repositório. Não permite credenciais de produção. A confirmação consulta a API do Mercado Pago no servidor e compara referência, moeda, valor e estado. Não há confirmação de comunicação com o provedor, webhook ou repasse real. Testes unitários e fluxo HTTP local passaram sem rede. As notas de implantação atualizadas abaixo prevalecem sobre as notas históricas acima.

## Acesso publicado de validação
O Railway exige autenticação temporária, definida no servidor, e utiliza uma conta administrativa separada. Somente a rota de saúde e os arquivos estáticos de instalação são públicos. Não use documentos, dados pessoais nem corridas reais nesta versão.

A interface agora registra um manifesto e service worker sem cache de dados privados, com ícones de 192 e 512 px. O botão Instalar UZAR abre a instalação nativa se o navegador permitir; em outros casos, mostra instruções do menu. A instalação física ainda precisa ser confirmada no celular.


## Revisão de primeiro acesso
- Rotas independentes: /passageiro, /motorista, /motociclista e /admin.
- Cadastro explícito, senha confirmada, login separado e recuperação com código aleatório de uso único. E-mail não é verificado; envio de e-mail depende de integração futura.
- Administração: a credencial antiga permanece até o primeiro acesso com código de ativação UZAR_ADMIN_SETUP_CODE (mínimo 24 caracteres), e-mail já autorizado e senha nova (mínimo 14 caracteres). O hash é salvo no banco e o código não pode ser usado de novo. Não armazenar código ou segredos no repositório.
- UZAR_PREVIEW_REQUIRED=0 libera a página de validação sem uma segunda autenticação Basic; o login individual e a central protegida continuam obrigatórios. Não usar dados reais. 
- Mercado Pago Orders: credencial de teste exclusiva MP_TEST_ACCESS_TOKEN e MP_TEST_BUYER_EMAIL, com UZAR_MP_TEST=1. O prefixo da chave APP_USR pode representar tanto teste como produção; apenas orders com identificador ORDTST são aceitas para redirecionamento e reconciliação de teste. Manter desativado até confirmação da credencial sandbox; repasse e cobrança real continuam não implementados.
- Sessões rotacionadas e com expiração, limite de tentativas de acesso, proteção básica CSRF. Não é uma auditoria de segurança comercial.

## Revisão de ativação (20/12/2026)
- Cadastro exige telefone brasileiro, nome, e-mail, senha confirmada e código de seis dígitos. O telefone é vinculado à conta após confirmação **do e-mail**; não significa telefone verificado por SMS. O login por e-mail de contas antigas continua funcionando. Login por telefone está disponível para os novos cadastros.
- Códigos gerados com `secrets`, expiram em dez minutos, uso único, cinco tentativas e intervalo mínimo de 60 s por destinatário/perfil/finalidade. O código fica na última linha do corpo do e-mail, nunca em uma resposta HTTP. O envio depende de SMTP: configure `UZAR_SMTP_HOST`, `UZAR_SMTP_PORT` (465 SSL ou outra porta STARTTLS), `UZAR_SMTP_USER`, `UZAR_SMTP_PASSWORD`, `UZAR_SMTP_FROM` e `UZAR_OTP_SECRET` (segredo aleatório com pelo menos 32 caracteres) em Railway. Não versionar segredos. Sem configuração, novos cadastros e recuperação por e-mail retornam indisponível; o login antigo e o bootstrap administrativo previamente autorizado são preservados. Códigos antigos de recuperação ainda podem ser utilizados uma vez. Não há SMS.
- Administração: envio exclusivo para UZAR_ADMIN_EMAIL, criação inicial e recuperação com nova senha de pelo menos 14 caracteres e revogação de sessões. Sem SMTP, a ativação inicial anterior por segredo de bootstrap é preservada.
- Avaliações persistentes de uma a cinco estrelas, uma por participante de corrida concluída; média e contagem disponíveis ao próprio usuário.
- Testes locais utilizam banco temporário e adaptador de e-mail simulado no processo de teste. Não confirmam entrega SMTP real. Prévia restrita permanece habilitada; não divulgar para uso comercial enquanto as integrações, segurança, documentos e mapas não estiverem validados.
