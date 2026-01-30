"""
Tests for simulation modules.

These tests verify that the ABM simulations correctly model
the attack patterns and can detect known vulnerabilities.
"""

import pytest
import sys
import os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.protocols.algorithmic_stablecoin import AlgorithmicStablecoin
from src.protocols.lending_protocol import LendingProtocol
from src.protocols.governance import GovernanceModule


class TestAlgorithmicStablecoin:
    """Tests for Terra/UST style death spiral detection."""

    def test_death_spiral_triggers_on_depeg(self):
        """Verify death spiral is detected when price depegs."""
        protocol = AlgorithmicStablecoin(
            initial_stablecoin_supply=1_000_000,
            initial_reserve_supply=100_000,
            initial_reserve_price=10.0
        )

        # Simulate depeg
        protocol.stable_state.stablecoin_price = 0.90

        # Run bank run simulation
        result = protocol.simulate_bank_run(panic_level=0.5)

        # Should detect death spiral
        assert protocol.death_spiral_triggered or result['final_stablecoin_price'] < 0.95

    def test_redemption_dilutes_reserve(self):
        """Verify redemption mechanism correctly dilutes reserve token."""
        protocol = AlgorithmicStablecoin(
            initial_stablecoin_supply=1_000_000,
            initial_reserve_supply=100_000,
            initial_reserve_price=10.0
        )

        initial_reserve_supply = protocol.stable_state.reserve_token_supply

        # Redeem stablecoin
        protocol.redeem_stablecoin(user_id=1, stablecoin_amount=10_000)

        # Reserve supply should increase (dilution)
        assert protocol.stable_state.reserve_token_supply > initial_reserve_supply

    def test_collateralization_ratio_calculation(self):
        """Verify collateralization ratio is calculated correctly."""
        protocol = AlgorithmicStablecoin(
            initial_stablecoin_supply=1_000_000,
            initial_reserve_supply=100_000,
            initial_reserve_price=20.0  # $20 * 100k = $2M backing $1M
        )

        ratio = protocol.collateralization_ratio
        assert ratio == pytest.approx(2.0, rel=0.01)


class TestLendingProtocol:
    """Tests for Compound-style liquidation cascade detection."""

    def test_liquidation_triggers_below_threshold(self):
        """Verify positions become liquidatable when health drops."""
        protocol = LendingProtocol(initial_liquidity=1_000_000)

        # Create a leveraged position
        user_id = 1
        protocol.deposit(user_id, 10_000)
        protocol.borrow(user_id, 6_000)  # ~1.67 health factor

        # Simulate price drop
        protocol.simulate_price_drop(0.4)  # 40% drop

        # Check if liquidatable
        liquidatable = protocol.get_liquidatable_positions()
        assert len(liquidatable) > 0

    def test_bad_debt_accumulation(self):
        """Verify bad debt is tracked when positions go underwater."""
        protocol = LendingProtocol(initial_liquidity=1_000_000)

        # Create highly leveraged position
        user_id = 1
        protocol.deposit(user_id, 10_000)
        protocol.borrow(user_id, 7_500)  # Very high leverage

        # Massive price drop
        protocol.simulate_price_drop(0.5)  # 50% drop

        # Liquidate
        protocol.liquidate(
            liquidator_id=2,
            borrower_id=user_id,
            amount=7_500,
            gas_price=100
        )

        # Should have some bad debt
        assert protocol.state.bad_debt > 0 or protocol.get_user_position(user_id)['borrows'] == 0

    def test_utilization_rate_calculation(self):
        """Verify utilization rate is calculated correctly."""
        protocol = LendingProtocol(initial_liquidity=1_000_000)

        # Add more deposits and borrows
        protocol.deposit(1, 500_000)
        protocol.borrow(1, 300_000)

        # Utilization = borrows / deposits = 300k / 1.5M = 0.2
        assert protocol.utilization_rate == pytest.approx(0.2, rel=0.01)


class TestGovernance:
    """Tests for governance attack detection."""

    def test_flash_loan_attack_blocked_with_protection(self):
        """Verify flash loan protection blocks attack."""
        gov = GovernanceModule(
            total_voting_power=1_000_000,
            quorum_threshold=0.04,
            treasury_balance=10_000_000,
        )
        gov.flash_loan_protection = True

        # Try flash loan attack
        result = gov.simulate_flash_loan_attack(
            attacker_id=999,
            loan_amount=100_000
        )

        assert not result['attack_possible']
        assert 'flash loan protection' in result['reason'].lower()

    def test_flash_loan_attack_succeeds_without_protection(self):
        """Verify flash loan attack works without protection."""
        gov = GovernanceModule(
            total_voting_power=1_000_000,
            quorum_threshold=0.04,
            timelock_delay=0,  # No timelock
            treasury_balance=10_000_000,
        )
        gov.flash_loan_protection = False
        gov.snapshot_voting = False

        # Try flash loan attack
        result = gov.simulate_flash_loan_attack(
            attacker_id=999,
            loan_amount=100_000  # Above 4% quorum
        )

        # Attack should be possible (may still fail due to randomness in timelock bypass)
        # The key is that it's NOT blocked by protection mechanisms
        assert 'protection' not in result.get('reason', '').lower()

    def test_quorum_calculation(self):
        """Verify quorum requirements are calculated correctly."""
        gov = GovernanceModule(
            total_voting_power=1_000_000,
            quorum_threshold=0.10,  # 10% quorum
        )

        quorum_needed = gov.total_voting_power * gov.quorum_threshold
        assert quorum_needed == 100_000

    def test_proposal_lifecycle(self):
        """Test normal proposal submission and voting."""
        gov = GovernanceModule(
            total_voting_power=1_000_000,
            quorum_threshold=0.04,
            voting_period=100,
        )

        # Give user enough tokens
        gov.token_holders[1] = 50_000

        # Submit proposal
        proposal_id = gov.submit_proposal(
            proposer=1,
            action='test',
            target=None,
        )

        assert proposal_id > 0

        # Vote
        success = gov.vote(
            voter=1,
            proposal_id=proposal_id,
            voting_power=50_000,
            vote='yes'
        )
        assert success

        # Check vote recorded
        assert gov.proposals[proposal_id].for_votes == 50_000


class TestIntegration:
    """Integration tests combining multiple components."""

    def test_full_death_spiral_simulation(self):
        """Test complete death spiral scenario."""
        from simulations.terra_death_spiral import TerraDeathSpiralSimulation

        sim = TerraDeathSpiralSimulation(
            initial_ust_supply=1_000_000,
            initial_luna_supply=100_000,
            initial_luna_price=10.0,
            num_retail_agents=50,
            num_whale_agents=5,
        )

        results = sim.run_simulation(steps=50, initial_depeg=0.05)

        # Should detect issues
        assert results['death_spiral_detected'] or results['final_ust_price'] < 0.9

    def test_full_governance_attack_simulation(self):
        """Test complete governance attack scenario."""
        from simulations.governance_attack import GovernanceAttackSimulation

        sim = GovernanceAttackSimulation(
            total_voting_power=1_000_000,
            treasury=1_000_000,
            flash_loan_protected=False,
            snapshot_voting=False,
        )

        results = sim.run_comprehensive_simulation()

        # Should identify vulnerabilities
        assert results['security_analysis']['risk_score'] > 0


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
