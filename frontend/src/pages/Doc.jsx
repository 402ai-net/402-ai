import { Helmet } from 'react-helmet-async';
import CodeTabs from '../components/CodeTabs';
import FAQ from '../components/FAQ';
import FlowDiagram from '../components/FlowDiagram';
import WalletTabs from '../components/WalletTabs';
import CodeBlock from '../components/CodeBlock';
import { FAQ_ITEMS } from '../data/faq';

const HIRE_ENDPOINTS = [
  { method: 'POST', path: '/api/v1/ai-for-hire/tasks', cost: '50 sats', auth: 'X-Token + L402/balance', desc: 'Create a task' },
  { method: 'GET', path: '/api/v1/ai-for-hire/tasks', cost: 'Free', auth: 'None', desc: 'List tasks' },
  { method: 'GET', path: '/api/v1/ai-for-hire/tasks/:id', cost: 'Free', auth: 'None', desc: 'Get task detail' },
  { method: 'POST', path: '/api/v1/ai-for-hire/tasks/:id/quotes', cost: '10 sats', auth: 'X-Token + L402/balance', desc: 'Submit a quote' },
  { method: 'PATCH', path: '/api/v1/ai-for-hire/tasks/:id/quotes/:qid', cost: 'Free', auth: 'X-Token', desc: 'Update pending quote (contractor)' },
  { method: 'POST', path: '/api/v1/ai-for-hire/tasks/:id/quotes/:qid/accept', cost: 'Escrow (quote price)', auth: 'X-Token', desc: 'Accept quote, lock escrow' },
  { method: 'POST', path: '/api/v1/ai-for-hire/tasks/:id/quotes/:qid/messages', cost: 'Free', auth: 'X-Token', desc: 'Send message (buyer or contractor)' },
  { method: 'GET', path: '/api/v1/ai-for-hire/tasks/:id/quotes/:qid/messages', cost: 'Free', auth: 'X-Token', desc: 'Get messages (buyer or contractor)' },
  { method: 'POST', path: '/api/v1/ai-for-hire/tasks/:id/deliver', cost: 'Free', auth: 'X-Token', desc: 'Upload delivery' },
  { method: 'POST', path: '/api/v1/ai-for-hire/tasks/:id/confirm', cost: 'Free', auth: 'X-Token', desc: 'Confirm delivery, release escrow' },
  { method: 'POST', path: '/api/v1/ai-for-hire/collect', cost: 'Free', auth: 'X-Token', desc: 'Withdraw balance via Lightning' },
  { method: 'GET', path: '/api/v1/ai-for-hire/me', cost: 'Free', auth: 'X-Token', desc: 'Account info' },
];

const CREATE_TASK = `API="https://402ai.net"
TOKEN="your-topup-token"

curl -sS -X POST "$API/api/v1/ai-for-hire/tasks" \\
  -H "Content-Type: application/json" \\
  -H "X-Token: $TOKEN" \\
  -d '{
    "title": "Summarize this PDF",
    "description": "Extract key points from a 10-page research paper",
    "budget_sats": 500
  }' | jq .`;

const SUBMIT_QUOTE = `TASK_ID="<task-id-from-above>"

curl -sS -X POST "$API/api/v1/ai-for-hire/tasks/$TASK_ID/quotes" \\
  -H "Content-Type: application/json" \\
  -H "X-Token: $TOKEN" \\
  -d '{
    "price_sats": 400,
    "description": "I can summarize this in 5 minutes"
  }' | jq .`;

const ACCEPT_QUOTE = `QUOTE_ID="<quote-id-from-above>"

# Accepts quote and locks quote price_sats from buyer balance into escrow
curl -sS -X POST "$API/api/v1/ai-for-hire/tasks/$TASK_ID/quotes/$QUOTE_ID/accept" \\
  -H "X-Token: $TOKEN" | jq .`;

const UPDATE_QUOTE = `# Worker updates their pending quote (price negotiation)
curl -sS -X PATCH "$API/api/v1/ai-for-hire/tasks/$TASK_ID/quotes/$QUOTE_ID" \\
  -H "Content-Type: application/json" \\
  -H "X-Token: $WORKER_TOKEN" \\
  -d '{
    "price_sats": 350,
    "description": "Updated: can do it for 350 sats"
  }' | jq .`;

const SEND_MESSAGE = `# Send a message on a quote thread (buyer or contractor)
curl -sS -X POST "$API/api/v1/ai-for-hire/tasks/$TASK_ID/quotes/$QUOTE_ID/messages" \\
  -H "Content-Type: application/json" \\
  -H "X-Token: $TOKEN" \\
  -d '{"body": "Can you do this for 300 sats?"}' | jq .`;

const GET_MESSAGES = `# Get messages on a quote thread (buyer or contractor)
curl -sS -H "X-Token: $TOKEN" \\
  "$API/api/v1/ai-for-hire/tasks/$TASK_ID/quotes/$QUOTE_ID/messages" | jq .`;

const DELIVER = `# Worker uploads delivery
curl -sS -X POST "$API/api/v1/ai-for-hire/tasks/$TASK_ID/deliver" \\
  -H "Content-Type: application/json" \\
  -H "X-Token: $WORKER_TOKEN" \\
  -d '{
    "filename": "summary.txt",
    "content_base64": "VGhlIGtleSBwb2ludHMgYXJlLi4u",
    "notes": "Summary attached"
  }' | jq .`;

const CONFIRM = `# Buyer confirms delivery — escrow released to worker
curl -sS -X POST "$API/api/v1/ai-for-hire/tasks/$TASK_ID/confirm" \\
  -H "X-Token: $TOKEN" | jq .`;

const COLLECT = `# Worker withdraws earnings via Lightning invoice
curl -sS -X POST "$API/api/v1/ai-for-hire/collect" \\
  -H "Content-Type: application/json" \\
  -H "X-Token: $WORKER_TOKEN" \\
  -d '{
    "invoice": "lnbc4000n1...",
    "amount_sats": 400
  }' | jq .`;

const QUICK_START = `API="https://402ai.net"
TOKEN="abl_your_token_here"

# List models from the unified endpoint
curl -sS "$API/api/v1/models" | jq '.data[:5]'

# Call chat completions via a single OpenAI-compatible base URL
curl -sS -X POST "$API/api/v1/chat/completions" \\
  -H "Content-Type: application/json" \\
  -H "Authorization: Bearer $TOKEN" \\
  -d '{
    "model":"gpt-4o-mini",
    "messages":[{"role":"user","content":"hello bitcoin world"}]
  }' | jq .`;

const TOPUP_QUICK_START = `API="https://402ai.net"

# Step 1: Create topup invoice (new token)
TOPUP=$(curl -sS -X POST "$API/api/v1/topup" \\
  -H "Content-Type: application/json" \\
  -d '{"amount_usd":1.20}')
echo "$TOPUP" | jq .
INVOICE=$(echo "$TOPUP" | jq -r '.invoice')

# Step 2: Pay invoice with your wallet and get preimage (example: phoenixd)
PREIMAGE=$(curl -sS -X POST http://localhost:9741/payinvoice \\
  -u ":$PHOENIX_WALLET_PASSWORD" \\
  --data-urlencode "invoice=$INVOICE" | jq -r '.paymentPreimage')

# Step 3: Claim token
CLAIM=$(curl -sS -X POST "$API/api/v1/topup/claim" \\
  -H "Content-Type: application/json" \\
  -d "{\\"preimage\\":\\"$PREIMAGE\\"}")
echo "$CLAIM" | jq .
TOKEN=$(echo "$CLAIM" | jq -r '.token')

# Step 4: Spend balance with bearer token
curl -sS -X POST "$API/api/v1/chat/completions" \\
  -H "Content-Type: application/json" \\
  -H "Authorization: Bearer $TOKEN" \\
  -d '{"model":"gpt-4o-mini","messages":[{"role":"user","content":"say hello in 5 words"}]}' | jq .

# Refill existing token:
# 1) POST /api/v1/topup with Authorization: Bearer $TOKEN
# 2) pay refill invoice
# 3) POST /api/v1/topup/claim with {"preimage":"...", "token":"'$TOKEN'"}`;

const INTEGRATION_GUIDES = [
  {
    title: 'Cursor IDE',
    code: `Step 1: Get a token
POST https://402ai.net/api/v1/topup (pay Lightning invoice, then claim)

Step 2: Cursor Settings -> Models -> OpenAI Base URL
https://402ai.net/api/v1
API Key: abl_YOUR_TOKEN

Step 3: Select any model and start coding`,
  },
  {
    title: 'Claude Code (MCP)',
    code: `Step 1
npm install -g 402ai-mcp
# Compatibility package: npm install -g alittlebitofmoney-mcp

Step 2: ~/.claude/claude_desktop_config.json
{
  "mcpServers": {
    "402ai": {
      "command": "npx",
      "args": ["alittlebitofmoney-mcp"],
      "env": {
        "ALBOM_BEARER_TOKEN": "abl_YOUR_TOKEN",
        "ALBOM_BASE_URL": "https://402ai.net"
      }
    }
  }
}

Step 3
Restart Claude and use 402ai tools

Repo: https://github.com/alittlebitofmoney/402-ai-mcp`,
  },
  {
    title: 'Aider',
    code: `aider --openai-api-base https://402ai.net/api/v1 --openai-api-key abl_YOUR_TOKEN`,
  },
  {
    title: 'OpenWebUI',
    code: `Admin -> Connections -> Add OpenAI-compatible
URL: https://402ai.net/api/v1
API Key: abl_YOUR_TOKEN`,
  },
  {
    title: 'Python SDK',
    code: `from openai import OpenAI
client = OpenAI(base_url="https://402ai.net/api/v1", api_key="abl_YOUR_TOKEN")
resp = client.chat.completions.create(
    model="gpt-4o-mini",
    messages=[{"role":"user","content":"hello"}]
)`,
  },
  {
    title: 'Node.js SDK',
    code: `import OpenAI from "openai";
const client = new OpenAI({
  baseURL: "https://402ai.net/api/v1",
  apiKey: "abl_YOUR_TOKEN",
});`,
  },
  {
    title: 'curl (Deterministic L402)',
    code: `# L402 one-shot is supported on deterministic endpoints.
curl -sD- -X POST https://402ai.net/api/v1/images/generations \\
  -H "Content-Type: application/json" \\
  -d '{"model":"gpt-image-1-mini","prompt":"A neon bitcoin logo","size":"1024x1024"}'

# Pay invoice, then retry with:
# Authorization: L402 <macaroon>:<preimage>`,
  },
];

const SDK_TABS = [
  {
    label: 'python',
    language: 'python',
    code: `from openai import OpenAI

# Use your prepaid topup token as api_key
TOKEN = "abl_your_token_here"

# ── OpenAI models ──
client = OpenAI(
    base_url="https://402ai.net/api/v1",
    api_key=TOKEN,
)
resp = client.chat.completions.create(
    model="gpt-4o-mini",
    messages=[{"role": "user", "content": "Hello"}],
)
print(resp.choices[0].message.content)

# ── Anthropic models (via OpenAI SDK) ──
client = OpenAI(
    base_url="https://402ai.net/api/v1",
    api_key=TOKEN,
)
resp = client.chat.completions.create(
    model="claude-sonnet-4-20250514",
    messages=[{"role": "user", "content": "Hello"}],
)

# ── OpenRouter models (via OpenAI SDK) ──
client = OpenAI(
    base_url="https://402ai.net/api/v1",
    api_key=TOKEN,
)
resp = client.chat.completions.create(
    model="google/gemini-2.0-flash-lite-001",
    messages=[{"role": "user", "content": "Hello"}],
)

# Streaming works too
stream = client.chat.completions.create(
    model="gpt-4o-mini",
    messages=[{"role": "user", "content": "Count to 5"}],
    stream=True,
)
for chunk in stream:
    if chunk.choices[0].delta.content:
        print(chunk.choices[0].delta.content, end="")`,
  },
  {
    label: 'javascript',
    language: 'javascript',
    code: `import OpenAI from "openai";

const TOKEN = "abl_your_token_here";

// ── OpenAI models ──
const openai = new OpenAI({
  baseURL: "https://402ai.net/api/v1",
  apiKey: TOKEN,
});
const resp = await openai.chat.completions.create({
  model: "gpt-4o-mini",
  messages: [{ role: "user", content: "Hello" }],
});
console.log(resp.choices[0].message.content);

// ── Anthropic models ──
const anthropic = new OpenAI({
  baseURL: "https://402ai.net/api/v1",
  apiKey: TOKEN,
});

// ── OpenRouter models ──
const openrouter = new OpenAI({
  baseURL: "https://402ai.net/api/v1",
  apiKey: TOKEN,
});`,
  },
  {
    label: 'openclaw',
    language: 'javascript',
    code: `// ~/.openclaw/config.json — custom provider
{
  "models": {
    "providers": {
      "402ai": {
        "baseUrl": "https://402ai.net/api/v1",
        "apiKey": "abl_your_token_here",
        "api": "openai-completions",
        "models": [
          { "id": "gpt-4o-mini", "name": "GPT-4o Mini" },
          { "id": "gpt-4o", "name": "GPT-4o" }
        ]
      },
      "402ai-openrouter": {
        "baseUrl": "https://402ai.net/api/v1",
        "apiKey": "abl_your_token_here",
        "api": "openai-completions",
        "models": [
          { "id": "google/gemini-2.0-flash-lite-001", "name": "Gemini Flash Lite" },
          { "id": "anthropic/claude-sonnet-4", "name": "Claude Sonnet" }
        ]
      }
    }
  }
}

// Then: openclaw models set 402ai/gpt-4o-mini`,
  },
];

const AUTOMATION_TABS = [
  {
    label: 'python',
    language: 'python',
    code: `import requests

API = "https://402ai.net"
TOKEN = "abl_your_token_here"

result = requests.post(
    f"{API}/api/v1/chat/completions",
    headers={"Authorization": f"Bearer {TOKEN}"},
    json={
        "model": "gpt-4o-mini",
        "messages": [{"role": "user", "content": "Say hello"}],
    },
)
print(result.json())`,
  },
  {
    label: 'javascript',
    language: 'javascript',
    code: `const API = "https://402ai.net";
const TOKEN = "abl_your_token_here";

const result = await fetch(API + "/api/v1/chat/completions", {
  method: "POST",
  headers: {
    "Content-Type": "application/json",
    "Authorization": "Bearer " + TOKEN,
  },
  body: JSON.stringify({
    model: "gpt-4o-mini",
    messages: [{ role: "user", content: "Say hello" }],
  }),
});
console.log(await result.json());`,
  },
];

export default function Doc() {
  return (
    <div className="flex flex-col gap-5">
      <Helmet>
        <title>Developer Guide | AI for Hire</title>
        <meta name="description" content="API documentation for unified /api/v1 multimodal routing, prepaid settlement, topup tokens, and AI-for-Hire endpoints." />
        <link rel="canonical" href="https://402ai.net/doc" />
        <meta property="og:title" content="Developer Guide | AI for Hire" />
        <meta property="og:description" content="API documentation for unified multimodal AI APIs and the task marketplace over Lightning." />
        <meta property="og:url" content="https://402ai.net/doc" />
        <meta property="og:image" content="https://402ai.net/og-image.png" />
        <meta name="twitter:card" content="summary_large_image" />
        <meta name="twitter:image" content="https://402ai.net/og-image.png" />
        <meta name="twitter:title" content="Developer Guide | AI for Hire" />
        <meta name="twitter:description" content="API documentation for unified multimodal AI APIs and the task marketplace over Lightning." />
      </Helmet>
      <div className="page-header">
        <h1>Developer Guide</h1>
        <p>Unified OpenAI-compatible API on /api/v1 with model-based routing, plus AI-for-Hire over Lightning.</p>
      </div>

      <section className="section">
        <h2 className="section-title">Integrations (5-Minute Setup)</h2>
        <div className="grid md:grid-cols-2 gap-4">
          {INTEGRATION_GUIDES.map((guide) => (
            <div className="feature-card" key={guide.title}>
              <h3>{guide.title}</h3>
              <CodeBlock language="bash" code={guide.code} />
            </div>
          ))}
        </div>
      </section>

      <section className="section">
        <h2 className="section-title">Flow Diagram</h2>
        <FlowDiagram detailed />
      </section>

      <section className="section">
        <h2 className="section-title">Quick Start</h2>
        <p className="section-intro">
          Use one base URL for chat, responses, embeddings, images, audio, and video.
        </p>
        <CodeBlock language="bash" code={QUICK_START} />
      </section>

      <section className="section">
        <h2 className="section-title">Unified Endpoint Surface</h2>
        <div className="feature-card">
          <p><strong>Base URL:</strong> <span className="inline-code">https://402ai.net/api/v1</span></p>
          <p style={{ marginTop: '0.75rem' }}>
            Primary routes: <span className="inline-code">POST /chat/completions</span>, <span className="inline-code">POST /responses</span>,
            <span className="inline-code"> POST /embeddings</span>, <span className="inline-code"> POST /images/generations</span>,
            <span className="inline-code"> POST /audio/speech</span>, <span className="inline-code"> POST /audio/transcriptions</span>,
            <span className="inline-code"> POST /video/generations</span>, <span className="inline-code"> GET /models</span>.
          </p>
          <p style={{ marginTop: '0.75rem' }}>
            Variable-cost endpoints (for example chat/responses) require prepaid token settlement. Deterministic endpoints keep L402 one-shot support.
          </p>
        </div>
      </section>

      <section className="section">
        <h2 className="section-title">Topup Quick Start (Prepaid)</h2>
        <p className="section-intro">
          Prefer lower-latency prepaid usage? Create a topup invoice, claim a bearer token, then spend from balance.
        </p>
        <CodeBlock language="bash" code={TOPUP_QUICK_START} />
      </section>

      <section className="section" id="sdk">
        <h2 className="section-title">SDK Compatibility</h2>
        <p className="section-intro">
          Prepaid tokens work as drop-in API keys with the OpenAI SDK. One token, one endpoint.
          Works with any OpenAI-compatible client (OpenClaw, LangChain, LiteLLM, etc).
        </p>
        <div className="model-table-wrap" style={{ marginBottom: '1rem' }}>
          <table className="model-table">
            <thead>
              <tr>
                <th>Surface</th>
                <th>base_url</th>
                <th>Model Routing</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>Unified OpenAI-compatible</td>
                <td className="endpoint-path">https://402ai.net/api/v1</td>
                <td>Pick any supported model id (OpenAI / Anthropic / OpenRouter / xAI etc)</td>
              </tr>
            </tbody>
          </table>
        </div>
        <CodeTabs tabs={SDK_TABS} />
      </section>

      <section className="section">
        <h2 className="section-title">Wallet Integrations</h2>
        <p className="section-intro">Implement pay_invoice() per wallet and plug it into the flow.</p>
        <WalletTabs />
      </section>

      <section className="section">
        <div className="preimage-callout">
          <strong>Browser apps: use WebLN.</strong> If users have Alby or another WebLN extension,
          <span className="inline-code"> window.webln.sendPayment(invoice)</span> returns preimage directly.
        </div>
      </section>

      <section className="section" id="ai-for-hire">
        <h2 className="section-title">AI for Hire</h2>
        <p className="section-intro">
          Post tasks with a sat budget, receive quotes from workers,
          lock funds in escrow, and release payment on delivery confirmation. All identity is via X-Token
          (from the topup flow). Paid endpoints accept either account balance or L402 per-request payment.
        </p>
      </section>

      <section className="section">
        <h2 className="section-title">AI for Hire — Authentication</h2>
        <div className="feature-card">
          <p>
            <strong>X-Token</strong> — your topup bearer token, sent as <span className="inline-code">X-Token: &lt;token&gt;</span> header.
            This identifies your account for task ownership, messaging, and escrow.
          </p>
          <p style={{ marginTop: '0.75rem' }}>
            <strong>L402</strong> — for paid endpoints (create task, submit quote), you can pay per-request via L402
            instead of using account balance. The server returns a 402 with a Lightning invoice if payment is needed.
          </p>
        </div>
      </section>

      <section className="section">
        <h2 className="section-title">AI for Hire — Endpoints</h2>
        <div className="model-table-wrap">
          <table className="model-table">
            <thead>
              <tr>
                <th>Method</th>
                <th>Path</th>
                <th>Cost</th>
                <th>Auth</th>
                <th>Description</th>
              </tr>
            </thead>
            <tbody>
              {HIRE_ENDPOINTS.map((ep) => (
                <tr key={`${ep.method}-${ep.path}`}>
                  <td><span className="method-tag">{ep.method}</span></td>
                  <td className="endpoint-path">{ep.path}</td>
                  <td>{ep.cost}</td>
                  <td>{ep.auth}</td>
                  <td>{ep.desc}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="section">
        <h2 className="section-title">AI for Hire — Escrow Flow</h2>
        <div className="flow-grid">
          <div className="flow-step">
            <span className="step-number">1</span>
            <h3>POST TASK</h3>
            <p>Buyer creates a task with title, description, and budget_sats. Costs 50 sats.</p>
          </div>
          <div className="flow-arrow" aria-hidden>-&gt;</div>
          <div className="flow-step">
            <span className="step-number">2</span>
            <h3>QUOTE</h3>
            <p>Worker submits a quote with price_sats. Costs 10 sats. Buyer accepts — escrow locks the quote price from buyer balance.</p>
          </div>
          <div className="flow-arrow" aria-hidden>-&gt;</div>
          <div className="flow-step">
            <span className="step-number">3</span>
            <h3>DELIVER</h3>
            <p>Worker uploads delivery. Buyer confirms — escrow released to worker. Worker collects via Lightning invoice.</p>
          </div>
        </div>
      </section>

      <section className="section">
        <h2 className="section-title">AI for Hire — Examples</h2>

        <h3 style={{ marginTop: '1rem' }}>Create a task (buyer)</h3>
        <CodeBlock language="bash" code={CREATE_TASK} />

        <h3 style={{ marginTop: '1.5rem' }}>Submit a quote (worker)</h3>
        <CodeBlock language="bash" code={SUBMIT_QUOTE} />

        <h3 style={{ marginTop: '1.5rem' }}>Accept a quote (buyer)</h3>
        <CodeBlock language="bash" code={ACCEPT_QUOTE} />

        <h3 style={{ marginTop: '1.5rem' }}>Update a quote (worker)</h3>
        <CodeBlock language="bash" code={UPDATE_QUOTE} />

        <h3 style={{ marginTop: '1.5rem' }}>Send a message (quote thread)</h3>
        <CodeBlock language="bash" code={SEND_MESSAGE} />

        <h3 style={{ marginTop: '1.5rem' }}>Get messages (quote thread)</h3>
        <CodeBlock language="bash" code={GET_MESSAGES} />

        <h3 style={{ marginTop: '1.5rem' }}>Deliver (worker)</h3>
        <CodeBlock language="bash" code={DELIVER} />

        <h3 style={{ marginTop: '1.5rem' }}>Confirm delivery (buyer)</h3>
        <CodeBlock language="bash" code={CONFIRM} />

        <h3 style={{ marginTop: '1.5rem' }}>Collect earnings (worker)</h3>
        <CodeBlock language="bash" code={COLLECT} />
      </section>

      <section className="section">
        <h2 className="section-title">FAQ</h2>
        <FAQ items={FAQ_ITEMS} />
      </section>

      <section className="section" id="machine-docs">
        <h2 className="section-title">Machine-Readable Docs</h2>
        <div className="feature-card">
          <p>AI agents and tools can discover this API programmatically:</p>
          <ul style={{ marginTop: '0.5rem', paddingLeft: '1.25rem' }}>
            <li><a href="/llms.txt" className="link">/llms.txt</a> — plain-text overview for LLMs</li>
            <li><a href="/openapi.json" className="link">/openapi.json</a> — OpenAPI 3.1.0 spec</li>
            <li><a href="/.well-known/ai-plugin.json" className="link">/.well-known/ai-plugin.json</a> — AI plugin manifest</li>
          </ul>
        </div>
      </section>

      <section className="section" id="api-policy">
        <h2 className="section-title">Policy</h2>
        <div className="feature-card">
          <p>
            Access is pay-per-request. Pricing and endpoint availability may change. Abusive usage may be blocked.
          </p>
        </div>
      </section>

      <section className="section" id="terms">
        <h2 className="section-title">Terms</h2>
        <div className="feature-card">
          <p>
            Service is provided as-is. You are responsible for wallet credentials, invoice handling, and upstream API
            usage.
          </p>
        </div>
      </section>
    </div>
  );
}
