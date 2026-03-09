function toSats(modelConfig) {
  if (modelConfig && typeof modelConfig === 'object') {
    return Number(modelConfig.price_sats || 0);
  }
  return Number(modelConfig || 0);
}

function formatRate(modelConfig) {
  if (!modelConfig || typeof modelConfig !== 'object') {
    return null;
  }
  const input = modelConfig.input_usd_per_mtok;
  const output = modelConfig.output_usd_per_mtok;
  if (typeof input === 'number' && typeof output === 'number') {
    return `$${input.toFixed(2)} in / $${output.toFixed(2)} out per 1M tok`;
  }
  if (typeof modelConfig.usd_per_mchar === 'number') {
    return `$${modelConfig.usd_per_mchar.toFixed(2)} per 1M chars`;
  }
  if (typeof modelConfig.usd_per_minute_estimated === 'number') {
    return `$${modelConfig.usd_per_minute_estimated.toFixed(3)} per estimated minute`;
  }
  if (typeof modelConfig.usd_per_mtok === 'number') {
    return `$${modelConfig.usd_per_mtok.toFixed(2)} per 1M tok`;
  }
  if (typeof modelConfig.usd_per_second === 'number') {
    return `$${modelConfig.usd_per_second.toFixed(2)} per second`;
  }
  if (modelConfig.price_matrix && typeof modelConfig.price_matrix === 'object') {
    return 'quality/size matrix';
  }
  return null;
}

export default function ModelTable({ endpoint, satsToDisplay }) {
  const models = endpoint?.models || {};
  const entries = Object.entries(models);

  const regularRows = entries
    .filter(([name]) => name !== '_default')
    .sort(([a], [b]) => a.localeCompare(b));

  const defaultRow = entries.find(([name]) => name === '_default');
  if (defaultRow) {
    regularRows.push(['other models', defaultRow[1]]);
  }

  if (!regularRows.length) {
    return <div className="status-note">No model pricing configured.</div>;
  }

  return (
    <div className="model-table-wrap">
      <table className="model-table">
        <thead>
          <tr>
            <th>Model</th>
            <th>Pricing</th>
            <th>Output Cap</th>
          </tr>
        </thead>
        <tbody>
          {regularRows.map(([name, config]) => {
            const sats = toSats(config);
            const rate = formatRate(config);
            const usd = satsToDisplay ? satsToDisplay(sats) : null;
            const cap = config && typeof config === 'object' ? config.max_output_tokens : null;

            return (
              <tr key={name}>
                <td>{name}</td>
                <td>
                  {rate ? (
                    <span className="usd-value">{rate}</span>
                  ) : (
                    <span className="sats-value">{sats} sats {usd || ''}</span>
                  )}
                </td>
                <td>
                  <span className="usd-value">{cap || '-'}</span>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
