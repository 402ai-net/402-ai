import { renderToString } from 'react-dom/server';
import { StaticRouter } from 'react-router-dom/server';
import { HelmetProvider } from 'react-helmet-async';
import App from './App';

export async function prerender(data) {
  const helmetContext = {};
  const html = renderToString(
    <HelmetProvider context={helmetContext}>
      <StaticRouter location={data.url}>
        <App />
      </StaticRouter>
    </HelmetProvider>
  );

  const { helmet } = helmetContext;
  const helmetTitle = helmet?.title?.toString() || '';

  const head = {
    lang: 'en',
    title: helmetTitle.replace(/<\/?title[^>]*>/g, '').trim() || '402ai.net',
    elements: new Set(),
  };

  // Extract meta tags from helmet
  const metaString = helmet?.meta?.toString() || '';
  const metaRegex = /<meta\s+([^>]+)\/?>/g;
  let match;
  while ((match = metaRegex.exec(metaString)) !== null) {
    const props = {};
    const attrRegex = /(\w[\w-]*)="([^"]*)"/g;
    let attrMatch;
    while ((attrMatch = attrRegex.exec(match[1])) !== null) {
      props[attrMatch[1]] = attrMatch[2];
    }
    if (Object.keys(props).length > 0) {
      head.elements.add({ type: 'meta', props });
    }
  }

  // Extract link tags from helmet
  const linkString = helmet?.link?.toString() || '';
  const linkRegex = /<link\s+([^>]+)\/?>/g;
  while ((match = linkRegex.exec(linkString)) !== null) {
    const props = {};
    const attrRegex = /(\w[\w-]*)="([^"]*)"/g;
    let attrMatch;
    while ((attrMatch = attrRegex.exec(match[1])) !== null) {
      props[attrMatch[1]] = attrMatch[2];
    }
    if (Object.keys(props).length > 0) {
      head.elements.add({ type: 'link', props });
    }
  }

  // Extract script tags (JSON-LD) from helmet
  const scriptString = helmet?.script?.toString() || '';
  if (scriptString) {
    const scriptRegex = /<script([^>]*)>([\s\S]*?)<\/script>/g;
    while ((match = scriptRegex.exec(scriptString)) !== null) {
      const props = {};
      const attrRegex = /(\w[\w-]*)="([^"]*)"/g;
      let attrMatch;
      while ((attrMatch = attrRegex.exec(match[1])) !== null) {
        props[attrMatch[1]] = attrMatch[2];
      }
      props.children = match[2];
      head.elements.add({ type: 'script', props });
    }
  }

  return {
    html,
    head,
    links: new Set(['/doc', '/catalog', '/ai-for-hire']),
  };
}
