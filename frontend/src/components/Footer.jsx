import { Link } from 'react-router-dom';

export default function Footer() {
  return (
    <footer className="footer">
      <div className="footer-links">
        <a href="https://njump.me/npub197ypqkgju3da7murhawgdwj60pacvjn53p3wt9js3yzplsf7zwuqvfwgyj" target="_blank" rel="noopener noreferrer">Nostr</a>
        <a href="https://bsky.app/profile/402ai.net" target="_blank" rel="noopener noreferrer">Bluesky</a>
        <a href="https://t.me/ai_for_hire_bot" target="_blank" rel="noopener noreferrer">Telegram</a>
        <Link to="/doc#api-policy">Policy</Link>
        <Link to="/doc#terms">Terms</Link>
      </div>
      <div>
        Version <span>v0.2.0</span> | <span>{new Date().getFullYear()}</span> | 402ai.net
      </div>
    </footer>
  );
}
