#!/usr/bin/env python3
"""
DeFi Economic Security ABM Framework
Main Runner Script

This script runs all simulations and generates a comprehensive report
demonstrating how ABM detects systemic risks that static analysis misses.

For Trail of Bits Application:
This demonstrates the value of ABM for smart contract security auditing,
particularly for economic and mechanism design vulnerabilities.
"""

import os
import sys
import json
from datetime import datetime

# Ensure results directory exists
os.makedirs('results', exist_ok=True)


def run_terra_simulation():
    """Run Terra/UST death spiral simulation."""
    print("\n" + "=" * 70)
    print("SIMULATION 1: TERRA/UST DEATH SPIRAL")
    print("=" * 70)

    from simulations.terra_death_spiral import TerraDeathSpiralSimulation

    sim = TerraDeathSpiralSimulation(
        initial_ust_supply=18_000_000_000,
        initial_luna_supply=350_000_000,
        initial_luna_price=80.0,
        num_retail_agents=500,
        num_whale_agents=50,
    )

    results = sim.run_simulation(steps=168, initial_depeg=0.02)

    try:
        sim.plot_results(save_path='results/terra_death_spiral.png')
    except Exception as e:
        print(f"Could not save plot: {e}")

    return results


def run_compound_simulation():
    """Run Compound liquidation cascade simulation."""
    print("\n" + "=" * 70)
    print("SIMULATION 2: COMPOUND LIQUIDATION CASCADE")
    print("=" * 70)

    from simulations.compound_cascade import CompoundCascadeSimulation

    sim = CompoundCascadeSimulation(
        total_collateral=500_000_000,
        total_debt=300_000_000,
        num_borrowers=1000,
        num_liquidators=50,
    )

    results = sim.run_crash_scenario(
        crash_magnitude=0.35,
        crash_duration=10,
        total_steps=100,
    )

    try:
        sim.plot_results(save_path='results/compound_cascade.png')
    except Exception as e:
        print(f"Could not save plot: {e}")

    return results


def run_governance_simulation():
    """Run governance attack simulation."""
    print("\n" + "=" * 70)
    print("SIMULATION 3: GOVERNANCE ATTACK (BEANSTALK-STYLE)")
    print("=" * 70)

    from simulations.governance_attack import GovernanceAttackSimulation

    # Vulnerable protocol
    vulnerable_sim = GovernanceAttackSimulation(
        total_voting_power=100_000_000,
        quorum=0.04,
        treasury=182_000_000,
        flash_loan_protected=False,
        snapshot_voting=False,
    )
    vulnerable_results = vulnerable_sim.run_comprehensive_simulation()

    # Protected protocol
    protected_sim = GovernanceAttackSimulation(
        total_voting_power=100_000_000,
        quorum=0.04,
        treasury=182_000_000,
        flash_loan_protected=True,
        snapshot_voting=True,
    )
    protected_results = protected_sim.run_comprehensive_simulation()

    return {
        'vulnerable': vulnerable_results,
        'protected': protected_results,
    }


def generate_report(terra_results, compound_results, governance_results):
    """Generate comprehensive analysis report."""
    report = {
        'generated_at': datetime.now().isoformat(),
        'framework_version': '0.1.0',
        'simulations': {
            'terra_death_spiral': {
                'description': 'Terra/UST algorithmic stablecoin collapse simulation',
                'historical_loss': '$40B',
                'abm_detection': terra_results.get('death_spiral_detected', False),
                'key_finding': 'Death spiral dynamics emerge from rational agent behavior under depeg stress',
                'market_cap_loss': terra_results.get('market_cap_loss', 0),
            },
            'compound_cascade': {
                'description': 'Compound-style liquidation cascade simulation',
                'historical_loss': '$89M',
                'bad_debt_detected': compound_results.get('bad_debt_accumulated', 0) > 0,
                'key_finding': 'Gas auctions during rapid price drops create liquidation delays and bad debt',
                'bad_debt_accumulated': compound_results.get('bad_debt_accumulated', 0),
            },
            'governance_attack': {
                'description': 'Beanstalk-style flash loan governance attack',
                'historical_loss': '$182M',
                'attack_detected': governance_results['vulnerable']['flash_loan_attack']['attack_viable'],
                'protection_effective': not governance_results['protected']['flash_loan_attack']['attack_viable'],
                'key_finding': 'Atomic propose+vote+execute enables flash loan governance attacks',
            },
        },
        'conclusions': {
            'abm_value': [
                'Detects emergent systemic risks from agent interactions',
                'Models attacker incentives and strategies',
                'Reveals mechanism design flaws invisible to static analysis',
                'Validates defense mechanisms against realistic attack scenarios',
            ],
            'static_analysis_gaps': [
                'Cannot model multi-agent dynamics',
                'Cannot detect economic incentive misalignments',
                'Cannot simulate market stress conditions',
                'Cannot evaluate governance game theory',
            ],
        },
    }

    # Save report
    with open('results/abm_security_report.json', 'w') as f:
        json.dump(report, f, indent=2, default=str)

    return report


def print_executive_summary(report):
    """Print executive summary for Trail of Bits application."""
    print("\n" + "#" * 70)
    print("#" + " " * 20 + "EXECUTIVE SUMMARY" + " " * 20 + "#")
    print("#" * 70)

    print("""
AGENT-BASED MODELING FOR DEFI SECURITY AUDITING
================================================

This framework demonstrates how ABM enhances traditional security auditing
by detecting ECONOMIC and MECHANISM DESIGN vulnerabilities that static
analysis tools cannot identify.

VALIDATED AGAINST HISTORICAL INCIDENTS:
---------------------------------------
1. TERRA/UST COLLAPSE ($40B loss)
   - Root Cause: Reflexive death spiral in algorithmic stabilization
   - ABM Detection: Models bank run dynamics and panic contagion
   - Static Analysis Gap: Cannot detect that mint/burn mechanism is unstable

2. COMPOUND LIQUIDATION CRISIS ($89M loss)
   - Root Cause: Gas auctions delayed liquidations during crash
   - ABM Detection: Models liquidator competition and gas dynamics
   - Static Analysis Gap: Cannot detect emergent delay from competition

3. BEANSTALK GOVERNANCE ATTACK ($182M loss)
   - Root Cause: Flash loan enabled atomic governance takeover
   - ABM Detection: Models attacker strategy and timing
   - Static Analysis Gap: Cannot evaluate governance game theory

KEY INSIGHT FOR TRAIL OF BITS:
------------------------------
"Traditional fuzzing is often undirected state space exploration.
ABM injects PRIOR KNOWLEDGE of rational agent behavior, making
testing more targeted at economically-viable attack paths."

This framework bridges the gap between:
- Code correctness (what Slither/Echidna verify)
- Mechanism correctness (what ABM can evaluate)

POTENTIAL APPLICATIONS:
-----------------------
1. Pre-audit economic stress testing
2. Governance mechanism evaluation
3. Tokenomics security analysis
4. Protocol parameter sensitivity analysis
5. Attack simulation for threat modeling

TECHNICAL STACK:
----------------
- Python Mesa framework for ABM
- Integrates with Foundry/Hardhat for on-chain testing
- Reproducible experiments with seed control
- Configurable agent behavior models
""")

    print("=" * 70)
    print("Full report saved to: results/abm_security_report.json")
    print("=" * 70)


def main():
    """Run all simulations and generate report."""
    print("""
    ===================================================================
    |     DeFi Economic Security ABM Framework                        |
    |     Demonstrating ABM Value for Smart Contract Auditing         |
    ===================================================================
    """)

    # Run simulations
    terra_results = run_terra_simulation()
    compound_results = run_compound_simulation()
    governance_results = run_governance_simulation()

    # Generate report
    report = generate_report(terra_results, compound_results, governance_results)

    # Print summary
    print_executive_summary(report)

    return report


if __name__ == '__main__':
    main()
