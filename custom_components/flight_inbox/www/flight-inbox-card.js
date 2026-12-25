class FlightInboxCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
  }

  setConfig(config) {
    if (!config.entity) {
      throw new Error("entity muss gesetzt sein");
    }
    this._config = config;
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  getCardSize() {
    return 3;
  }

  _formatTime(iso) {
    if (!iso) return "–";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return "–";
    return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  }

  _delayBadge(minutes) {
    if (minutes === null || minutes === undefined) return "";
    if (minutes <= 0) return "";
    return `<span class="delay">+${minutes} min</span>`;
  }

  _passengers(flight) {
    const list = flight.passengers || [];
    if (!list.length) return "";
    return `<div class="passengers">${list.join(" · ")}</div>`;
  }

  _flightCard(flight) {
    const origin = flight.origin || "?";
    const dest = flight.destination || "?";
    const depShow = this._formatTime(flight.dep_estimated || flight.dep_scheduled);
    const arrShow = this._formatTime(flight.arr_estimated || flight.arr_scheduled);
    const progress = Math.max(0, Math.min(100, flight.progress ?? 0));
    const inAir = flight.in_air || flight.status === "en_route";
    const landed = flight.status === "landed";
    const airline = flight.airline || "";
    const statusClass = landed ? "landed" : inAir ? "active" : "upcoming";

    return `
      <article class="flight ${statusClass}">
        <header>
          <div class="route">
            <strong>${origin}</strong>
            <span class="arrow">→</span>
            <strong>${dest}</strong>
          </div>
          <div class="meta">${flight.flight_number}${airline ? ` · ${airline}` : ""}</div>
          ${this._passengers(flight)}
        </header>
        <div class="times">
          <div class="col dep">
            <div class="label">Abflug</div>
            <div class="time">${depShow}</div>
            ${this._delayBadge(flight.dep_delay_min)}
          </div>
          <div class="col mid">
            <div class="track">
              <div class="bar"><div class="fill" style="width:${progress}%"></div></div>
              <div class="plane" style="left:calc(${progress}% - 10px)">✈</div>
            </div>
            <div class="duration">${inAir ? "In der Luft" : landed ? "Gelandet" : "Geplant"}</div>
          </div>
          <div class="col arr">
            <div class="label">Ankunft</div>
            <div class="time">${arrShow}</div>
            ${this._delayBadge(flight.arr_delay_min)}
          </div>
        </div>
      </article>
    `;
  }

  _render() {
    if (!this.shadowRoot || !this._hass) return;

    const entityId = this._config.entity;
    const state = this._hass.states[entityId];
    const maxFlights = this._config.max_flights ?? 3;

    let flights = [];
    if (state && state.attributes && Array.isArray(state.attributes.flights)) {
      flights = state.attributes.flights.slice(0, maxFlights);
    }

    const empty =
      flights.length === 0
        ? `<div class="empty">Keine anstehenden Flüge</div>`
        : flights.map((f) => this._flightCard(f)).join("");

    this.shadowRoot.innerHTML = `
      <style>
        :host { display: block; }
        .card {
          padding: 16px;
          overflow: hidden;
          font-family: var(--ha-font-family, sans-serif);
          background: var(--ha-card-background, var(--card-background-color, #fff));
          border-radius: var(--ha-card-border-radius, 12px);
          box-shadow: var(--ha-card-box-shadow, 0 2px 4px rgba(0,0,0,0.1));
        }
        .title {
          font-size: 1.1rem;
          font-weight: 600;
          margin-bottom: 12px;
        }
        .flight {
          background: var(--secondary-background-color, #f4f4f5);
          border-radius: 16px;
          padding: 14px 16px;
          margin-bottom: 12px;
        }
        .flight.active {
          background: linear-gradient(
            135deg,
            var(--primary-color) 0%,
            color-mix(in srgb, var(--primary-color) 70%, #000) 100%
          );
          color: var(--text-primary-color, #fff);
        }
        .flight.landed { opacity: 0.65; }
        header .route {
          font-size: 1.25rem;
          display: flex;
          align-items: center;
          gap: 8px;
        }
        .arrow { opacity: 0.8; }
        .meta, .passengers {
          font-size: 0.8rem;
          opacity: 0.85;
          margin-top: 4px;
        }
        .times {
          display: grid;
          grid-template-columns: 1fr 1.4fr 1fr;
          gap: 8px;
          margin-top: 14px;
          align-items: end;
        }
        .label {
          font-size: 0.7rem;
          text-transform: uppercase;
          opacity: 0.75;
        }
        .time {
          font-size: 1.35rem;
          font-weight: 600;
          line-height: 1.2;
        }
        .delay {
          color: #ff453a;
          font-weight: 700;
          font-size: 0.85rem;
          margin-top: 2px;
          display: inline-block;
        }
        .flight.active .delay { color: #ffd6d3; }
        .track {
          position: relative;
          height: 28px;
          display: flex;
          align-items: center;
        }
        .bar {
          width: 100%;
          height: 4px;
          background: rgba(127,127,127,0.35);
          border-radius: 4px;
          overflow: hidden;
        }
        .fill {
          height: 100%;
          background: var(--accent-color, var(--primary-color));
          border-radius: 4px;
        }
        .flight.active .fill { background: #fff; }
        .plane {
          position: absolute;
          top: 2px;
          font-size: 14px;
          transition: left 0.6s ease;
        }
        .duration {
          text-align: center;
          font-size: 0.72rem;
          opacity: 0.8;
          margin-top: 4px;
        }
        .empty {
          opacity: 0.7;
          text-align: center;
          padding: 24px;
        }
      </style>
      <div class="card">
        <div class="title">Nächste Flüge</div>
        ${empty}
      </div>
    `;
  }
}

customElements.define("flight-inbox-card", FlightInboxCard);

window.customCards = window.customCards || [];
window.customCards.push({
  type: "flight-inbox-card",
  name: "Flight Inbox",
  description: "Apple-ähnliche Flug-Widgets aus der Flight-Inbox-Integration",
  preview: true,
});