import Link from "next/link";

const steps = ["Add papers", "Explore evidence", "Build understanding"];

export default function Home() {
  return (
    <main className="shell">
      <aside className="sidebar" aria-label="Primary navigation">
        <Link className="brand" href="/" aria-label="ResearchGPT home">
          <span className="brand-mark">R</span>
          <span>ResearchGPT</span>
        </Link>
        <button className="new-research" type="button">
          <span aria-hidden="true">＋</span> New research
        </button>
        <div className="nav-group">
          <p className="nav-label">WORKSPACE</p>
          <a className="nav-item active" href="#collections">Collections</a>
          <a className="nav-item" href="#recent">Recent conversations</a>
        </div>
        <div className="sidebar-footer">
          <span className="status-dot" /> Your research space
        </div>
      </aside>

      <section className="main-panel">
        <header className="topbar">
          <span className="breadcrumb">Workspace <span>/</span> New research</span>
          <button className="avatar" type="button" aria-label="Account menu">R</button>
        </header>

        <div className="welcome" id="collections">
          <div className="eyebrow"><span /> YOUR RESEARCH, IN CONTEXT</div>
          <h1>Make sense of the<br /><em>whole literature.</em></h1>
          <p className="intro">
            Bring your papers together. Ask precise questions, follow the evidence,
            and keep every finding connected to its source.
          </p>
          <button className="primary-action" type="button">
            <span aria-hidden="true">＋</span> Start a research project
          </button>

          <div className="steps" aria-label="How ResearchGPT works">
            {steps.map((step, index) => (
              <div className="step" key={step}>
                <span className="step-number">0{index + 1}</span>
                <span>{step}</span>
              </div>
            ))}
          </div>

          <div className="empty-card" id="recent">
            <div className="empty-icon" aria-hidden="true">⌕</div>
            <div>
              <h2>Your library is ready for its first paper</h2>
              <p>Upload a PDF or add a web source to begin building your research space.</p>
            </div>
            <span className="arrow" aria-hidden="true">↗</span>
          </div>
        </div>
        <footer className="page-footer">A clear path from question to evidence.</footer>
      </section>
    </main>
  );
}
