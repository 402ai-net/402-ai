export default function FlowDiagram({ detailed = false }) {
  return (
    <div>
      <div className="flow-grid">
        <div className="flow-step">
          <span className="step-number">1</span>
          <h3>REQUEST</h3>
          <p>
            <span className="inline-code">POST /api/v1/&lt;endpoint&gt;</span>
            <br />
            Use a prepaid token for variable-cost endpoints.
          </p>
        </div>
        <div className="flow-arrow" aria-hidden>
          -&gt;
        </div>
        <div className="flow-step">
          <span className="step-number">2</span>
          <h3>ROUTE</h3>
          <p>
            402ai routes by model to the configured provider.
            <br />
            Cheapest eligible route is selected automatically.
          </p>
        </div>
        <div className="flow-arrow" aria-hidden>
          -&gt;
        </div>
        <div className="flow-step">
          <span className="step-number">3</span>
          <h3>SETTLE</h3>
          <p>
            Estimates are debited before execution.
            <br />
            Usage-based requests refund deltas after settlement.
          </p>
        </div>
      </div>

      {detailed ? (
        <div className="preimage-callout">
          <strong>L402 support remains available.</strong> Deterministic endpoints can still use
          <span className="inline-code"> Authorization: L402 {'<macaroon>:<preimage>'}</span>.
          Variable-cost endpoints require prepaid token settlement.
        </div>
      ) : null}
    </div>
  );
}
