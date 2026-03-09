function escapeForSingleQuotedShell(value) {
  return String(value).replace(/'/g, "'\"'\"'");
}

function routeFor(endpointPath) {
  const path = endpointPath || '';
  if (!path) {
    return '/api/v1';
  }
  if (path.startsWith('/v1/')) {
    return `/api${path}`;
  }
  if (path.startsWith('/')) {
    return path;
  }
  return `/api/v1/${path}`;
}

function toPythonLiteral(value, indent = 0) {
  const spacing = ' '.repeat(indent);

  if (Array.isArray(value)) {
    if (!value.length) {
      return '[]';
    }
    const items = value.map((item) => `${' '.repeat(indent + 4)}${toPythonLiteral(item, indent + 4)}`);
    return `\n${spacing}[\n${items.join(',\n')}\n${spacing}]`;
  }

  if (value && typeof value === 'object') {
    const entries = Object.entries(value);
    if (!entries.length) {
      return '{}';
    }
    const lines = entries.map(
      ([key, inner]) => `${' '.repeat(indent + 4)}${JSON.stringify(key)}: ${toPythonLiteral(inner, indent + 4).trimStart()}`
    );
    return `\n${spacing}{\n${lines.join(',\n')}\n${spacing}}`;
  }

  if (typeof value === 'string') {
    return JSON.stringify(value);
  }
  if (typeof value === 'boolean') {
    return value ? 'True' : 'False';
  }
  if (value === null) {
    return 'None';
  }
  return String(value);
}

function normalizeMultipartFields(example) {
  const fields = { ...(example?.fields || {}) };
  const fileField = example?.file_field;

  if (fileField && !(fileField in fields) && example?.file_name) {
    fields[fileField] = `@${example.file_name}`;
  }

  return fields;
}

function pythonDataObject(fields, fileField) {
  const entries = Object.entries(fields).filter(([key]) => key !== fileField);
  if (!entries.length) {
    return '{}';
  }

  const body = entries
    .map(([key, value]) => `${JSON.stringify(key)}: ${JSON.stringify(String(value))}`)
    .join(', ');
  return `{${body}}`;
}

function fileNameFromValue(value, fallback) {
  if (typeof value === 'string' && value.startsWith('@')) {
    return value.slice(1);
  }
  return fallback || 'upload.bin';
}

function buildMultipartFormLines(fields, fileField, fileName, fileComment) {
  const lines = [];

  Object.entries(fields).forEach(([key, value]) => {
    if (key === fileField) {
      return;
    }
    lines.push(`form.append(${JSON.stringify(key)}, ${JSON.stringify(String(value))});`);
  });

  if (fileComment) {
    lines.push(`// ${fileComment}`);
  }
  lines.push(
    `form.append(${JSON.stringify(fileField)}, new File([], ${JSON.stringify(fileName)}), ${JSON.stringify(fileName)});`
  );

  return lines;
}

function generateJsonSnippets(route, example) {
  const body = example?.body || { model: 'gpt-4o-mini' };
  const compact = JSON.stringify(body);
  const compactSafe = escapeForSingleQuotedShell(compact);
  const prettyJson = JSON.stringify(body, null, 2);
  const pythonPayload = toPythonLiteral(body).trimStart();

  return {
    curl: `API="https://402ai.net"
TOKEN="abl_your_token_here"
REQUEST='${compactSafe}'

curl -s -X POST "$API${route}" \\
  -H "Content-Type: application/json" \\
  -H "Authorization: Bearer $TOKEN" \\
  -d "$REQUEST" | jq .`,

    python: `import requests

API = "https://402ai.net"
TOKEN = "abl_your_token_here"
payload = ${pythonPayload}

resp = requests.post(
    f"{API}${route}",
    headers={"Authorization": f"Bearer {TOKEN}"},
    json=payload,
)
print(resp.json())`,

    javascript: `const API = "https://402ai.net";
const TOKEN = "abl_your_token_here";
const payload = ${prettyJson};

const resp = await fetch(\`${'${API}'}${route}\`, {
  method: "POST",
  headers: {
    "Content-Type": "application/json",
    "Authorization": "Bearer " + TOKEN,
  },
  body: JSON.stringify(payload),
});
console.log(await resp.json());`,
  };
}

function generateMultipartSnippets(route, example) {
  const fields = normalizeMultipartFields(example);
  const fileField = example?.file_field || 'file';
  const rawFileValue = fields[fileField] || `@${example?.file_name || 'upload.bin'}`;
  const fileName = fileNameFromValue(rawFileValue, example?.file_name);
  const fileComment = example?.file_comment || `${fileField} file from your app`;

  const curlFields = Object.entries(fields)
    .map(([key, value]) => {
      const asString = String(value);
      const formValue = asString.startsWith('@') ? asString : asString.replace(/"/g, '\\"');
      return `-F "${key}=${formValue}"`;
    })
    .join(' \\\n  ');

  const dataObject = pythonDataObject(fields, fileField);
  const jsLines = buildMultipartFormLines(fields, fileField, fileName, fileComment);

  return {
    curl: `API="https://402ai.net"
TOKEN="abl_your_token_here"

curl -s -X POST "$API${route}" \\
  -H "Authorization: Bearer $TOKEN" \\
  ${curlFields} | jq .`,

    python: `import requests

API = "https://402ai.net"
TOKEN = "abl_your_token_here"

with open("${fileName}", "rb") as upload_file:
    result = requests.post(
        f"{API}${route}",
        data=${dataObject},
        files={"${fileField}": upload_file},
        headers={"Authorization": f"Bearer {TOKEN}"},
    )
print(result.json())`,

    javascript: `const API = "https://402ai.net";
const TOKEN = "abl_your_token_here";

const form = new FormData();
${jsLines.join('\n').split('form.').join('form.')}

const result = await fetch(\`${'${API}'}${route}\`, {
  method: "POST",
  headers: {
    "Authorization": "Bearer " + TOKEN,
  },
  body: form,
});
console.log(await result.json());`,
  };
}

export function generateSnippets(apiName, endpointPath, example) {
  const route = routeFor(endpointPath);
  if (!example || !example.content_type) {
    return generateJsonSnippets(route, { content_type: 'json', body: { model: 'gpt-4o-mini' } });
  }

  if (example.content_type === 'multipart') {
    return generateMultipartSnippets(route, example);
  }
  return generateJsonSnippets(route, example);
}
