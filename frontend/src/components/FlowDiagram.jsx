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
            Use a bearer token for any endpoint. Paid endpoints can also start with an L402 challenge when called without a token.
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
            Usage-based requests reconcile deltas after settlement.
          </p>
        </div>
      </div>

      {detailed ? (
        <div className="preimage-callout">
          <strong>All paid endpoints can start with L402 or token balance.</strong>
          Variable-cost L402 calls settle against a conservative estimate based on current input plus the requested or default output cap, with no post-response refund. If a funded token is present it is used first; token-backed variable-cost calls reconcile against actual usage after the response returns. Retry paid calls with
          <span className="inline-code"> Authorization: L402 {'<macaroon>:<preimage>'}</span>.
          If a token is present but underfunded, the current API returns <span className="inline-code">insufficient_balance</span>; refill the same token and retry.
        </div>
      ) : null}
    </div>
  );
}
