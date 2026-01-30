# On-Chain Integration

This module connects the ABM framework to **real blockchain data**, proving it's not just academic simulation but a practical audit tool.

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                     On-Chain Integration                         │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│   ┌─────────────┐     ┌─────────────┐     ┌─────────────┐      │
│   │  Ethereum   │────▶│   Foundry   │────▶│   Python    │      │
│   │  Mainnet    │     │   Scripts   │     │   Reader    │      │
│   └─────────────┘     └─────────────┘     └─────────────┘      │
│          │                   │                   │               │
│          │                   │                   ▼               │
│          │                   │         ┌─────────────────┐      │
│          │                   │         │   ABM Models    │      │
│          │                   │         │  (Risk Analysis)│      │
│          │                   │         └─────────────────┘      │
│          │                   │                   │               │
│          ▼                   ▼                   ▼               │
│   ┌─────────────────────────────────────────────────────┐       │
│   │              Risk Assessment Report                  │       │
│   └─────────────────────────────────────────────────────┘       │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

## Quick Start

### 1. Python-based (Recommended)

```bash
# Set your RPC URL (Alchemy, Infura, etc.)
export ETH_RPC_URL="https://eth-mainnet.g.alchemy.com/v2/YOUR_KEY"

# Run live risk analysis
python onchain/live_risk_monitor.py
```

### 2. Foundry-based (Detailed Data)

```bash
cd onchain

# Install Foundry dependencies
forge install

# Fetch raw Aave data
forge script script/FetchAaveData.s.sol --rpc-url $ETH_RPC_URL -vvv
```

## What It Does

### 1. Reads Real Protocol State

```python
Protocol State (Block #19000000):
  Total Supply: $12.50B
  Total Borrow: $5.80B
  Utilization:  46.4%
```

### 2. Samples Actual User Positions

```python
Sampled users: 3
Avg health factor: 1.52
Min health factor: 1.18
Currently liquidatable: 0
```

### 3. Runs Stress Tests with Real Data

```python
10% ETH price drop: Debt at risk: 0.0%   [LOW]
20% ETH price drop: Debt at risk: 65.8%  [CRITICAL]
30% ETH price drop: Debt at risk: 65.8%  [CRITICAL]

CRITICAL THRESHOLD: 20% price drop
```

### 4. Compares to Historical Events

```python
Current utilization: 46.4%

Compound Nov2020: 85% utilization -> DAI cascade
Current is 38.6% lower -> SAFER
```

## Integration for Audits

### Pre-Audit Analysis

```bash
# Fork mainnet at specific block
export FORK_BLOCK=19000000

# Run comprehensive analysis
python onchain/live_risk_monitor.py --block $FORK_BLOCK --full-analysis
```

### Continuous Monitoring

```python
# In your monitoring script
from onchain.live_risk_monitor import AaveDataReader, run_live_risk_analysis

reader = AaveDataReader(rpc_url)
while True:
    results = run_live_risk_analysis(reader)
    if results['critical_threshold'] < 0.15:  # <15% drop is critical
        send_alert("Protocol at elevated risk!")
    sleep(3600)  # Check hourly
```

## Supported Protocols

| Protocol | Status | Data Available |
|----------|--------|----------------|
| Aave V3 | ✅ Implemented | TVL, positions, health factors |
| Compound V3 | 🔄 Planned | - |
| MakerDAO | 🔄 Planned | - |
| Uniswap V3 | 🔄 Planned | - |

## Key Files

```
onchain/
├── foundry.toml              # Foundry config
├── src/
│   └── AaveDataReader.sol    # Solidity data reader
├── script/
│   └── FetchAaveData.s.sol   # Foundry fetch script
├── live_risk_monitor.py      # Python integration
└── README.md
```

## Why This Matters

**For Trail of Bits:**

> "This isn't just a simulation framework - it's a tool that can be deployed
> on real audits. Fork mainnet, load actual positions, run stress tests,
> generate reports with real numbers. That's the difference between
> academic research and practical security tooling."

## Example Output

```json
{
  "live_analysis": {
    "protocol": {
      "total_supply_usd": 12500000000,
      "total_borrow_usd": 5800000000,
      "utilization_rate": 0.464
    },
    "stress_tests": [
      {"scenario": "20% ETH drop", "debt_at_risk": "65.8%", "risk": "CRITICAL"}
    ],
    "critical_threshold": 0.20
  },
  "data_source": "LIVE",
  "timestamp": "2024-01-15T10:30:00"
}
```
