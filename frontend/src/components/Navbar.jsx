import { Link, NavLink } from 'react-router-dom';

function navClass({ isActive }) {
  return `nav-link ${isActive ? 'active' : ''}`.trim();
}

export default function Navbar() {
  return (
    <header className="top-nav">
      <Link className="brand" to="/">
        <span className="brand-core">AI FOR </span>
        <span className="brand-accent">HIRE</span>
      </Link>
      <nav className="nav-links" aria-label="Main Navigation">
        <NavLink to="/" className={navClass} end>
          Home
        </NavLink>
        <NavLink to="/catalog" className={navClass}>
          API Catalog
        </NavLink>
        <NavLink to="/doc" className={navClass}>
          Developer Guide
        </NavLink>
        <NavLink to="/ai-for-hire" className={navClass}>
          AI for Hire
        </NavLink>
        <NavLink to="/topup" className={navClass}>
          Top Up
        </NavLink>
      </nav>
    </header>
  );
}
