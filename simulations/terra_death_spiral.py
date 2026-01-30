"""
Terra/UST Death Spiral Simulation

This simulation reproduces the May 2022 Terra collapse, demonstrating
how ABM can detect algorithmic stablecoin death spiral risks that
static analysis tools cannot identify.

Historical Context:
- Terra UST was an algorithmic stablecoin pegged to $1
- LUNA served as the reserve/collateral token
- Users could always redeem UST for $1 worth of LUNA
- When UST depegged, redemptions minted new LUNA, diluting supply
- This created a reflexive death spiral: depeg -> redemption -> dilution -> price drop -> more depeg

Key Insight for Trail of Bits:
Static analysis can verify that the mint/burn mechanism is correctly implemented,
but it CANNOT detect that the mechanism itself is unstable under stress conditions.
ABM models the EMERGENT behavior of rational agents responding to market conditions.
"""

import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from typing import Dict, Any, List, Optional
import numpy as np
import matplotlib.pyplot as plt
from dataclasses import dataclass

from src.protocols.algorithmic_stablecoin import AlgorithmicStablecoin


@dataclass
class AgentBehavior:
    """Simplified agent for death spiral simulation."""
    holdings_ust: float
    holdings_luna: float
    panic_threshold: float  # Price deviation that triggers redemption
    is_whale: bool = False


class TerraDeathSpiralSimulation:
    """
    Simulates the Terra/UST death spiral.

    Demonstrates:
    1. How small perturbations can trigger systemic collapse
    2. The reflexive feedback loop between price and supply
    3. Why high Anchor yields masked fundamental instability
    """

    def __init__(
        self,
        initial_ust_supply: float = 18_000_000_000,  # $18B like real Terra
        initial_luna_supply: float = 350_000_000,
        initial_luna_price: float = 80.0,            # ~$80 pre-crash
        anchor_deposits_ratio: float = 0.72,          # 72% of UST in Anchor
        num_retail_agents: int = 1000,
        num_whale_agents: int = 50,
    ):
        self.protocol = AlgorithmicStablecoin(
            initial_stablecoin_supply=initial_ust_supply,
            initial_reserve_supply=initial_luna_supply,
            initial_reserve_price=initial_luna_price,
            anchor_rate=0.20,  # 20% APY
        )

        # Initialize Anchor deposits
        self.protocol.stable_state.anchor_deposits = initial_ust_supply * anchor_deposits_ratio

        # Create agent population
        self.agents = self._create_agents(num_retail_agents, num_whale_agents, initial_ust_supply)

        # Tracking
        self.history = {
            'ust_price': [1.0],
            'luna_price': [initial_luna_price],
            'ust_supply': [initial_ust_supply],
            'luna_supply': [initial_luna_supply],
            'redemptions': [0],
            'anchor_withdrawals': [0],
            'market_cap': [initial_ust_supply + initial_luna_supply * initial_luna_price],
        }

    def _create_agents(
        self,
        num_retail: int,
        num_whales: int,
        total_ust: float
    ) -> List[AgentBehavior]:
        """Create agent population with realistic distribution."""
        agents = []

        # Retail agents: smaller holdings, varied panic thresholds
        retail_ust = total_ust * 0.4  # 40% held by retail
        for _ in range(num_retail):
            agents.append(AgentBehavior(
                holdings_ust=retail_ust / num_retail * np.random.lognormal(0, 0.5),
                holdings_luna=np.random.lognormal(5, 2),
                panic_threshold=np.random.uniform(0.02, 0.10),  # 2-10% depeg triggers panic
                is_whale=False,
            ))

        # Whale agents: larger holdings, lower panic thresholds (sophisticated)
        whale_ust = total_ust * 0.3  # 30% held by whales (rest in Anchor)
        for _ in range(num_whales):
            agents.append(AgentBehavior(
                holdings_ust=whale_ust / num_whales * np.random.lognormal(0, 0.3),
                holdings_luna=np.random.lognormal(10, 1),
                panic_threshold=np.random.uniform(0.01, 0.05),  # Whales react faster
                is_whale=True,
            ))

        return agents

    def simulate_trigger_event(self, initial_depeg: float = 0.02):
        """
        Simulate the initial trigger (like the Curve pool drain).

        In reality, large UST sales on Curve caused initial depeg.
        """
        # Initial price impact
        self.protocol.stable_state.stablecoin_price = 1 - initial_depeg

        print(f"TRIGGER: Initial depeg to ${1 - initial_depeg:.4f}")
        print(f"Initial conditions:")
        print(f"  UST Supply: ${self.protocol.stable_state.stablecoin_supply / 1e9:.2f}B")
        print(f"  LUNA Price: ${self.protocol.stable_state.reserve_token_price:.2f}")
        print(f"  Market Cap: ${self.protocol.reserve_market_cap / 1e9:.2f}B")
        print()

    def run_step(self, step: int) -> Dict[str, float]:
        """Run one simulation step (e.g., 1 hour)."""
        state = self.protocol.stable_state
        current_price = state.stablecoin_price
        depeg = 1 - current_price

        total_redemptions = 0
        anchor_withdrawals = 0

        # Each agent decides whether to redeem/withdraw
        for agent in self.agents:
            if depeg > agent.panic_threshold:
                # Agent panics - redeem UST for LUNA
                if agent.holdings_ust > 0:
                    redeem_amount = agent.holdings_ust * min(0.5, depeg * 5)  # More panic = more redemption
                    success, luna_received = self.protocol.redeem_stablecoin(-1, redeem_amount)

                    if success:
                        agent.holdings_ust -= redeem_amount
                        agent.holdings_luna += luna_received
                        total_redemptions += redeem_amount

                        # Whale behavior: immediately sell LUNA
                        if agent.is_whale:
                            # This creates additional sell pressure
                            luna_sell_impact = luna_received / state.reserve_token_supply * 0.1
                            state.reserve_token_price *= (1 - luna_sell_impact)

        # Anchor withdrawals (people pulling yield deposits)
        if depeg > 0.03:  # 3% depeg triggers Anchor run
            withdrawal_rate = min(0.1, depeg * 2)  # Up to 10% of Anchor per step
            withdrawal_amount = state.anchor_deposits * withdrawal_rate
            success, actual = self.protocol.withdraw_from_anchor(-1, withdrawal_amount)
            if success:
                anchor_withdrawals = actual

                # These withdrawals often convert to redemptions
                redemption_from_anchor = actual * 0.5 * depeg
                self.protocol.redeem_stablecoin(-1, redemption_from_anchor)
                total_redemptions += redemption_from_anchor

        # Update market sentiment
        sentiment = 1 - (depeg * 3)  # Depeg reduces sentiment
        sentiment = max(0.3, sentiment)  # Floor at 0.3
        self.protocol.update_stablecoin_price(sentiment)

        # Record history
        self.history['ust_price'].append(state.stablecoin_price)
        self.history['luna_price'].append(state.reserve_token_price)
        self.history['ust_supply'].append(state.stablecoin_supply)
        self.history['luna_supply'].append(state.reserve_token_supply)
        self.history['redemptions'].append(total_redemptions)
        self.history['anchor_withdrawals'].append(anchor_withdrawals)
        self.history['market_cap'].append(
            state.stablecoin_supply + state.reserve_token_supply * state.reserve_token_price
        )

        return {
            'ust_price': state.stablecoin_price,
            'luna_price': state.reserve_token_price,
            'redemptions': total_redemptions,
            'anchor_withdrawals': anchor_withdrawals,
        }

    def run_simulation(self, steps: int = 168, initial_depeg: float = 0.02) -> Dict[str, Any]:
        """
        Run complete death spiral simulation.

        steps: Number of time steps (168 = 1 week of hourly steps)
        initial_depeg: Initial price deviation that triggers the spiral
        """
        print("=" * 60)
        print("TERRA/UST DEATH SPIRAL SIMULATION")
        print("=" * 60)
        print()

        self.simulate_trigger_event(initial_depeg)

        for step in range(steps):
            result = self.run_step(step)

            # Print progress at key moments
            if step % 24 == 0 or result['ust_price'] < 0.5:
                print(f"Hour {step:3d}: UST=${result['ust_price']:.4f}, "
                      f"LUNA=${result['luna_price']:.4f}, "
                      f"Redemptions=${result['redemptions']/1e6:.1f}M")

            # Check for collapse
            if result['ust_price'] < 0.1 or result['luna_price'] < 0.01:
                print(f"\n*** PROTOCOL COLLAPSE at hour {step} ***")
                break

        return self._generate_report()

    def _generate_report(self) -> Dict[str, Any]:
        """Generate analysis report."""
        initial_mcap = self.history['market_cap'][0]
        final_mcap = self.history['market_cap'][-1]

        initial_ust = self.history['ust_supply'][0]
        final_ust = self.history['ust_supply'][-1]

        initial_luna_price = self.history['luna_price'][0]
        final_luna_price = self.history['luna_price'][-1]

        report = {
            'death_spiral_detected': self.protocol.death_spiral_triggered,
            'initial_market_cap': initial_mcap,
            'final_market_cap': final_mcap,
            'market_cap_loss': initial_mcap - final_mcap,
            'market_cap_loss_pct': (initial_mcap - final_mcap) / initial_mcap * 100,
            'final_ust_price': self.history['ust_price'][-1],
            'final_luna_price': final_luna_price,
            'luna_price_drop_pct': (initial_luna_price - final_luna_price) / initial_luna_price * 100,
            'ust_burned': initial_ust - final_ust,
            'total_redemptions': sum(self.history['redemptions']),
            'hours_to_collapse': len(self.history['ust_price']) - 1,
        }

        print()
        print("=" * 60)
        print("SIMULATION RESULTS")
        print("=" * 60)
        print(f"Death Spiral Triggered: {report['death_spiral_detected']}")
        print(f"Market Cap Loss: ${report['market_cap_loss']/1e9:.2f}B ({report['market_cap_loss_pct']:.1f}%)")
        print(f"Final UST Price: ${report['final_ust_price']:.4f}")
        print(f"LUNA Price Drop: {report['luna_price_drop_pct']:.1f}%")
        print(f"Time to Collapse: {report['hours_to_collapse']} hours")
        print()
        print("KEY INSIGHT: This collapse pattern was UNDETECTABLE by static analysis")
        print("because the vulnerability is in the MECHANISM DESIGN, not the code.")
        print("ABM revealed the reflexive feedback loop that causes death spirals.")

        return report

    def plot_results(self, save_path: Optional[str] = None):
        """Generate visualization of the death spiral."""
        fig, axes = plt.subplots(2, 2, figsize=(14, 10))

        # UST Price
        ax1 = axes[0, 0]
        ax1.plot(self.history['ust_price'], 'b-', linewidth=2)
        ax1.axhline(y=1.0, color='g', linestyle='--', label='Peg')
        ax1.axhline(y=0.9, color='orange', linestyle='--', label='Warning')
        ax1.axhline(y=0.5, color='r', linestyle='--', label='Critical')
        ax1.set_xlabel('Hours')
        ax1.set_ylabel('UST Price ($)')
        ax1.set_title('UST Depeg Dynamics')
        ax1.legend()
        ax1.grid(True, alpha=0.3)

        # LUNA Price (log scale)
        ax2 = axes[0, 1]
        ax2.semilogy(self.history['luna_price'], 'purple', linewidth=2)
        ax2.set_xlabel('Hours')
        ax2.set_ylabel('LUNA Price ($) - Log Scale')
        ax2.set_title('LUNA Price Collapse')
        ax2.grid(True, alpha=0.3)

        # Supply Dynamics
        ax3 = axes[1, 0]
        ax3.plot(np.array(self.history['ust_supply']) / 1e9, 'b-', label='UST Supply')
        ax3.plot(np.array(self.history['luna_supply']) / 1e6, 'purple', label='LUNA Supply (millions)')
        ax3.set_xlabel('Hours')
        ax3.set_ylabel('Supply')
        ax3.set_title('Supply Dynamics (UST in billions, LUNA in millions)')
        ax3.legend()
        ax3.grid(True, alpha=0.3)

        # Redemption Activity
        ax4 = axes[1, 1]
        ax4.bar(range(len(self.history['redemptions'])),
                np.array(self.history['redemptions']) / 1e6,
                alpha=0.7, label='Redemptions')
        ax4.set_xlabel('Hours')
        ax4.set_ylabel('Redemptions ($M)')
        ax4.set_title('Redemption Activity')
        ax4.grid(True, alpha=0.3)

        plt.tight_layout()

        if save_path:
            plt.savefig(save_path, dpi=150, bbox_inches='tight')
            print(f"\nPlot saved to {save_path}")
        else:
            plt.show()


def main():
    """Run the Terra death spiral simulation."""
    sim = TerraDeathSpiralSimulation(
        initial_ust_supply=18_000_000_000,
        initial_luna_supply=350_000_000,
        initial_luna_price=80.0,
        num_retail_agents=500,
        num_whale_agents=50,
    )

    # Simulate with a 2% initial depeg (like the Curve pool drain)
    results = sim.run_simulation(steps=168, initial_depeg=0.02)

    # Generate visualization
    try:
        sim.plot_results(save_path='results/terra_death_spiral.png')
    except Exception as e:
        print(f"Could not save plot: {e}")
        print("Run with matplotlib display available to see visualization")

    return results


if __name__ == '__main__':
    main()
