# DeFi Economic Security ABM Framework

A research framework demonstrating how Agent-Based Modeling can detect systemic risks in DeFi protocols that traditional static analysis tools miss.

## Motivation

Traditional security tools (Slither, Echidna) excel at finding:
- Logic bugs, reentrancy, integer overflow
- Single-path exploits

But they **cannot** detect:
- **Emergent systemic risks** from rational agent interactions
- **Economic attacks** (MEV, sandwich attacks, governance manipulation)
- **Cascading failures** under market stress

This framework bridges that gap.

## Historical Case Studies Validated

| Protocol | Incident | Loss | ABM Detection |
|----------|----------|------|---------------|
| Terra/Luna | Death Spiral | $40B | Bank run dynamics |
| Compound | DAI Liquidation Crisis | $89M | Cascading liquidations |
| Beanstalk | Governance Attack | $182M | Flash loan voting |
| Mango Markets | Oracle Manipulation | $114M | Price manipulation + liquidation |

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    ABM Simulation Engine                     │
│  ┌─────────┐  ┌─────────┐  ┌─────────┐  ┌─────────────────┐ │
│  │Borrowers│  │Lenders  │  │Liquida- │  │  Attackers      │ │
│  │         │  │         │  │  tors   │  │ (MEV/Governance)│ │
│  └────┬────┘  └────┬────┘  └────┬────┘  └────────┬────────┘ │
│       │            │            │                 │          │
│       └────────────┴────────────┴─────────────────┘          │
│                           │                                   │
│                    ┌──────▼──────┐                           │
│                    │   Protocol  │                           │
│                    │   State     │                           │
│                    └──────┬──────┘                           │
└───────────────────────────┼─────────────────────────────────┘
                            │
              ┌─────────────┴─────────────┐
              │                           │
      ┌───────▼───────┐          ┌────────▼────────┐
      │  Local Test   │          │  Ethereum       │
      │  (Anvil/HH)   │          │  Mainnet (RPC)  │
      └───────────────┘          └─────────────────┘
                                         │
                                 ┌───────▼───────┐
                                 │  Aave V3      │
                                 │  Real Data    │
                                 └───────────────┘
```

## Quick Start

```bash
# Install dependencies
pip install -r requirements.txt

# Run Terra/Luna death spiral simulation
python -m simulations.terra_death_spiral

# Run Compound liquidation cascade simulation
python -m simulations.compound_cascade

# Run governance attack simulation
python -m simulations.governance_attack
```

## On-Chain Integration

This framework connects to **real blockchain data** - not just simulations.

```bash
# Set your RPC URL (Alchemy, Infura, etc.)
export ETH_RPC_URL="https://eth-mainnet.g.alchemy.com/v2/YOUR_KEY"

# Run live Aave V3 risk analysis
python onchain/live_risk_monitor.py
```

**What it does:**
1. Reads real protocol state (TVL, utilization, reserves)
2. Samples actual user positions and health factors
3. Runs stress tests with real data
4. Compares to historical crisis conditions

```
Protocol State (Block #19000000):
  Total Supply: $12.50B
  Total Borrow: $5.80B
  Utilization:  46.4%

Stress Test Results:
  10% ETH drop: Debt at risk: 0.0%   [LOW]
  20% ETH drop: Debt at risk: 65.8%  [CRITICAL]

CRITICAL THRESHOLD: 20% price drop
```

See [onchain/README.md](onchain/README.md) for detailed integration docs.

## Key Findings

This framework can reproduce and **predict** the following attack vectors:

1. **Bank Run Dynamics**: When > 15% of rational agents simultaneously withdraw, algorithmic stabilization mechanisms fail
2. **Liquidation Cascades**: Under 30% price drops, liquidator competition creates gas auctions that delay liquidations, causing bad debt
3. **Governance Timing Attacks**: Flash loan voting is viable when proposal delay < block confirmation time

## Project Structure

```
TobABM/
├── src/
│   ├── agents/           # Agent implementations (borrowers, liquidators, etc.)
│   ├── protocols/        # Protocol simulations (lending, stablecoin, governance)
│   └── market/           # Market state and price dynamics
├── simulations/
│   ├── terra_death_spiral.py    # Terra/Luna collapse simulation
│   ├── compound_cascade.py      # Liquidation cascade simulation
│   ├── governance_attack.py     # Flash loan governance attack
│   ├── historical_validation.py # Predictive capability proof
│   └── advanced_analysis.py     # Phase transitions, contagion, MEV
├── onchain/
│   ├── src/              # Solidity contracts for on-chain data reading
│   ├── script/           # Foundry scripts
│   └── live_risk_monitor.py     # Python-based live monitoring
└── tests/
```

## For Security Researchers

This framework provides:
- Configurable agent behavior models (risk-averse, neutral, aggressive)
- Market stress scenario generators
- Integration with local Ethereum nodes for realistic gas simulation
- **Live on-chain data integration** via Web3.py and Foundry
- Fork mainnet at any block for historical analysis
- Reproducible experiments with seed control

## For Auditors

```bash
# Fork mainnet at specific block for pre-audit analysis
export FORK_BLOCK=19000000
python onchain/live_risk_monitor.py --block $FORK_BLOCK

# Continuous monitoring during audit engagement
python onchain/live_risk_monitor.py --monitor --interval 3600
```

## Author

Built as a demonstration of ABM applications in smart contract security auditing.
