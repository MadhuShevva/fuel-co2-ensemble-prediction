import { Link, NavLink, Outlet } from "react-router-dom";
import { useAuth } from "../auth/AuthProvider";

export function Layout() {
  const { user, signOut } = useAuth();
  return (
    <div className="app">
      <a className="skip-link" href="#main">Skip to content</a>
      <header className="topbar">
        <Link to="/" className="brand" aria-label="Fuelprint home">Fuel<span>print</span></Link>
        <nav className="nav" aria-label="Main">
          <NavLink to="/sample">Sample report</NavLink>
          {user && <NavLink to="/vehicles">My vehicles</NavLink>}
          {user && <NavLink to="/account">Account</NavLink>}
        </nav>
        {user
          ? <button className="btn ghost" onClick={() => void signOut()}>Sign out</button>
          : <Link className="btn" to="/sign-in">Sign in</Link>}
      </header>
      <Outlet />
      <footer className="footer">
        Estimates come from a model trained on public driving logs; they are not a measurement and not a legal emissions figure. Fuelprint is a final-year project.
      </footer>
    </div>
  );
}
