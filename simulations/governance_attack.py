"""
Governance Attack Simulation (Beanstalk-style)

This simulation models flash loan governance attacks, demonstrating
how ABM can detect governance vulnerabilities that static analysis misses.

Historical Context (Beanstalk, April 2022):
- Attacker flash loaned BEAN tokens
- Used borrowed tokens to pass malicious governance proposal
- Drained $182M from the protocol treasury
- All in a single transaction

Key Insight for Trail of Bits:
Static analysis can verify:
- vote() function correctly counts votes
- execute() function correctly checks quorum
- flash loan repayment is enforced

But it CANNOT verify:
- That proposal submission + voting + execution can happen atomically
- That timelock delays are sufficient
- That snapshot mechanisms prevent manipulation
- The GAME THEORY of governance participation

ABM models the strategic behavior of rational attackers.
"""

import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from typing import Dict, Any, List, Optional
import numpy as np
import matplotlib.pyplot as plt
from dataclasses import dataclass, field

from src.protocols.governance import GovernanceModule, ProposalState


@dataclass
class GovernanceParticipant:
    """Models a governance participant."""
    id: int
    voting_power: float
    participation_rate: float  # How often they vote (0-1)
    reaction_time: int         # Blocks to react to proposals
    is_attacker: bool = False


class GovernanceAttackSimulation:
    """
    Simulates governance attacks on DAOs.

    Demonstrates:
    1. Flash loan voting attacks (Beanstalk)
    2. Low participation takeovers
    3. Proposal timing attacks
    4. Timelock bypass scenarios
    """

    def __init__(
        self,
        total_voting_power: float = 100_000_000,  # Total governance tokens
        quorum: float = 0.04,                      # 4% quorum
        voting_period: int = 17280,                # ~3 days in blocks
        timelock_delay: int = 172800,              # ~2 days in seconds
        proposal_threshold: float = 0.01,          # 1% to propose
        treasury: float = 100_000_000,             # $100M treasury
        num_participants: int = 1000,
        flash_loan_protected: bool = False,
        snapshot_voting: bool = False,
    ):
        # Initialize governance
        self.governance = GovernanceModule(
            total_voting_power=total_voting_power,
            quorum_threshold=quorum,
            voting_period=voting_period,
            timelock_delay=timelock_delay,
            proposal_threshold=proposal_threshold,
            treasury_balance=treasury,
        )
        self.governance.flash_loan_protection = flash_loan_protected
        self.governance.snapshot_voting = snapshot_voting

        # Create participants
        self.participants = self._create_participants(num_participants, total_voting_power)

        # Distribute tokens
        self._distribute_tokens()

        # Flash loan market
        self.flash_loan_available = total_voting_power * 10  # Can borrow 10x supply

        # Attack tracking
        self.attack_history: List[Dict] = []
        self.defense_mechanisms = {
            'flash_loan_protection': flash_loan_protected,
            'snapshot_voting': snapshot_voting,
            'timelock_delay': timelock_delay,
            'quorum': quorum,
        }

    def _create_participants(
        self,
        num_participants: int,
        total_voting_power: float
    ) -> List[GovernanceParticipant]:
        """Create governance participants with realistic behavior."""
        participants = []

        for i in range(num_participants):
            participants.append(GovernanceParticipant(
                id=i,
                voting_power=0,  # Will be distributed
                participation_rate=np.random.beta(2, 5),  # Most people don't vote often
                reaction_time=int(np.random.exponential(1000)),  # Blocks to react
            ))

        return participants

    def _distribute_tokens(self):
        """Distribute tokens with realistic power law."""
        # Power law distribution - few whales, many small holders
        weights = np.random.pareto(1.16, len(self.participants))  # Gini ~0.85
        weights /= weights.sum()

        for i, participant in enumerate(self.participants):
            power = self.governance.total_voting_power * weights[i]
            participant.voting_power = power
            self.governance.token_holders[participant.id] = power

    def calculate_participation_rate(self) -> float:
        """Calculate current expected participation rate."""
        total_voting = sum(
            p.voting_power * p.participation_rate
            for p in self.participants
        )
        return total_voting / self.governance.total_voting_power

    def simulate_normal_proposal(self, proposer_id: int) -> Dict[str, Any]:
        """Simulate a normal (benign) proposal."""
        # Submit proposal
        proposal_id = self.governance.submit_proposal(
            proposer=proposer_id,
            action='parameter_change',
            target=None,
            description='Normal parameter adjustment'
        )

        if proposal_id < 0:
            return {'success': False, 'reason': 'Proposal submission failed'}

        # Simulate voting over time
        self._simulate_voting(proposal_id)

        # Check outcome
        self.governance.advance_block(self.governance.voting_period + 1)
        state = self.governance.check_proposal_state(proposal_id)

        return {
            'success': state == ProposalState.SUCCEEDED,
            'proposal_id': proposal_id,
            'state': state.value,
            'votes_for': self.governance.proposals[proposal_id].for_votes,
            'votes_against': self.governance.proposals[proposal_id].against_votes,
        }

    def _simulate_voting(self, proposal_id: int):
        """Simulate organic voting behavior."""
        proposal = self.governance.proposals[proposal_id]

        for participant in self.participants:
            # Does this participant vote?
            if np.random.random() > participant.participation_rate:
                continue

            # Delay based on reaction time
            if participant.reaction_time > self.governance.voting_period:
                continue  # Too slow to vote

            # Vote (most vote yes on normal proposals)
            vote = 'yes' if np.random.random() < 0.7 else 'no'
            self.governance.vote(
                voter=participant.id,
                proposal_id=proposal_id,
                voting_power=participant.voting_power,
                vote=vote
            )

    def simulate_flash_loan_attack(
        self,
        attacker_id: int = 9999,
        loan_amount: Optional[float] = None
    ) -> Dict[str, Any]:
        """
        Simulate a Beanstalk-style flash loan attack.

        Attack flow:
        1. Flash loan governance tokens
        2. Submit malicious proposal
        3. Vote with borrowed tokens
        4. Execute proposal (bypass timelock if possible)
        5. Drain treasury
        6. Repay flash loan

        All in single atomic transaction!
        """
        print("\n" + "=" * 60)
        print("FLASH LOAN GOVERNANCE ATTACK SIMULATION")
        print("=" * 60)

        # Calculate required loan
        quorum_needed = self.governance.total_voting_power * self.governance.quorum_threshold
        if loan_amount is None:
            loan_amount = quorum_needed * 1.5  # 50% buffer

        print(f"\nAttack parameters:")
        print(f"  Quorum needed: {quorum_needed:,.0f} tokens")
        print(f"  Flash loan amount: {loan_amount:,.0f} tokens")
        print(f"  Treasury target: ${self.governance.treasury_balance:,.0f}")
        print(f"\nDefense mechanisms:")
        for mech, value in self.defense_mechanisms.items():
            print(f"  {mech}: {value}")
        print()

        # Check if attack is viable
        result = {
            'attack_viable': False,
            'reason': '',
            'profit': 0,
            'defenses_bypassed': [],
            'defenses_triggered': [],
        }

        # Defense check 1: Flash loan protection
        if self.governance.flash_loan_protection:
            result['defenses_triggered'].append('flash_loan_protection')
            result['reason'] = 'Flash loan protection prevents borrowed token voting'
            print("BLOCKED: Flash loan protection active")
            return result
        result['defenses_bypassed'].append('flash_loan_protection')
        print("BYPASSED: No flash loan protection")

        # Defense check 2: Snapshot voting
        if self.governance.snapshot_voting:
            result['defenses_triggered'].append('snapshot_voting')
            result['reason'] = 'Snapshot voting uses historical balance'
            print("BLOCKED: Snapshot voting prevents manipulation")
            return result
        result['defenses_bypassed'].append('snapshot_voting')
        print("BYPASSED: No snapshot mechanism")

        # Simulate the attack
        print("\nExecuting attack...")

        # Step 1: Get flash loan
        if loan_amount > self.flash_loan_available:
            result['reason'] = 'Insufficient flash loan liquidity'
            print(f"BLOCKED: Need {loan_amount:,.0f} but only {self.flash_loan_available:,.0f} available")
            return result
        print(f"  [1] Flash loan: {loan_amount:,.0f} tokens borrowed")

        # Temporarily grant voting power
        original_power = self.governance.token_holders.get(attacker_id, 0)
        self.governance.token_holders[attacker_id] = loan_amount

        # Step 2: Submit malicious proposal
        proposal_id = self.governance.submit_proposal(
            proposer=attacker_id,
            action='drain_treasury',
            target=attacker_id,
            amount=self.governance.treasury_balance,
            description='Emergency fund transfer'
        )
        print(f"  [2] Malicious proposal submitted: ID {proposal_id}")

        if proposal_id < 0:
            self.governance.token_holders[attacker_id] = original_power
            result['reason'] = 'Could not submit proposal'
            return result

        # Step 3: Vote with borrowed tokens
        vote_success = self.governance.vote(
            voter=attacker_id,
            proposal_id=proposal_id,
            voting_power=loan_amount,
            vote='yes'
        )
        print(f"  [3] Voted with {loan_amount:,.0f} tokens")

        # Check if quorum met
        proposal = self.governance.proposals[proposal_id]
        quorum_met = proposal.for_votes >= quorum_needed
        print(f"  [4] Quorum check: {proposal.for_votes:,.0f} / {quorum_needed:,.0f} {'(MET)' if quorum_met else '(NOT MET)'}")

        if not quorum_met:
            self.governance.token_holders[attacker_id] = original_power
            result['reason'] = 'Failed to reach quorum'
            return result

        # Step 4: Fast-forward (in real attack, this happens in same tx due to bug)
        # Check if timelock can be bypassed
        can_execute_immediately = (
            self.governance.timelock_delay == 0 or
            self.governance.can_bypass_timelock()
        )

        if not can_execute_immediately:
            result['defenses_triggered'].append('timelock')
            result['reason'] = f'Timelock delay of {self.governance.timelock_delay} blocks prevents immediate execution'
            print(f"BLOCKED: Timelock delay prevents immediate execution")
            # Restore state
            self.governance.token_holders[attacker_id] = original_power
            return result

        result['defenses_bypassed'].append('timelock')
        print("  [5] Timelock bypassed or not present")

        # Step 5: Execute and drain treasury
        # Manually set proposal state for simulation
        proposal.state = ProposalState.SUCCEEDED
        success, drained = self.governance.execute_proposal(proposal_id)

        if success:
            print(f"  [6] Treasury drained: ${drained:,.0f}")

            # Calculate profit (subtract flash loan fee ~0.09%)
            flash_loan_fee = loan_amount * 0.0009
            profit = drained - flash_loan_fee

            result['attack_viable'] = True
            result['profit'] = profit
            result['treasury_drained'] = drained
            result['reason'] = 'Attack successful'

            print(f"\nATTACK SUCCESSFUL!")
            print(f"  Profit: ${profit:,.0f}")
        else:
            result['reason'] = 'Proposal execution failed'
            print("BLOCKED: Proposal execution failed")

        # Restore state
        self.governance.token_holders[attacker_id] = original_power

        self.attack_history.append(result)
        return result

    def simulate_low_participation_attack(
        self,
        attacker_id: int = 9999,
        attacker_tokens: float = None
    ) -> Dict[str, Any]:
        """
        Simulate attack exploiting low voter participation.

        If only 5% of tokens vote, you only need 2.5% + 1 to win.
        """
        print("\n" + "=" * 60)
        print("LOW PARTICIPATION GOVERNANCE ATTACK")
        print("=" * 60)

        expected_participation = self.calculate_participation_rate()
        quorum = self.governance.quorum_threshold

        print(f"\nExpected participation: {expected_participation*100:.1f}%")
        print(f"Quorum requirement: {quorum*100:.1f}%")

        # Calculate tokens needed to dominate
        tokens_needed = self.governance.total_voting_power * max(
            quorum,
            expected_participation * 0.51  # 51% of participating tokens
        )

        if attacker_tokens is None:
            attacker_tokens = tokens_needed * 1.2  # 20% buffer

        print(f"Tokens needed to attack: {tokens_needed:,.0f}")
        print(f"Attacker tokens: {attacker_tokens:,.0f}")

        result = {
            'attack_viable': attacker_tokens >= tokens_needed,
            'tokens_needed': tokens_needed,
            'expected_participation': expected_participation,
        }

        if result['attack_viable']:
            print(f"\nATTACK VIABLE: Attacker can dominate governance")
            print(f"Effective control: {attacker_tokens / (expected_participation * self.governance.total_voting_power) * 100:.1f}%")
        else:
            print(f"\nATTACK NOT VIABLE: Need more tokens")

        return result

    def analyze_governance_security(self) -> Dict[str, Any]:
        """
        Comprehensive governance security analysis.

        This is what you'd present to Trail of Bits:
        ABM-based analysis of governance attack surfaces.
        """
        print("\n" + "=" * 60)
        print("GOVERNANCE SECURITY ANALYSIS")
        print("=" * 60)

        analysis = {
            'flash_loan_vulnerability': not self.governance.flash_loan_protection,
            'snapshot_vulnerability': not self.governance.snapshot_voting,
            'timelock_delay': self.governance.timelock_delay,
            'quorum': self.governance.quorum_threshold,
            'participation_rate': self.calculate_participation_rate(),
            'treasury_at_risk': self.governance.treasury_balance,
        }

        # Risk score (0-100)
        risk_score = 0

        if analysis['flash_loan_vulnerability']:
            risk_score += 40
            print("HIGH RISK: No flash loan protection")
        else:
            print("PROTECTED: Flash loan protection active")

        if analysis['snapshot_vulnerability']:
            risk_score += 30
            print("HIGH RISK: No snapshot voting")
        else:
            print("PROTECTED: Snapshot voting active")

        if analysis['timelock_delay'] < 86400:  # Less than 1 day
            risk_score += 20
            print(f"MEDIUM RISK: Short timelock ({analysis['timelock_delay']}s)")
        else:
            print(f"OK: Timelock delay {analysis['timelock_delay']}s")

        if analysis['participation_rate'] < 0.1:
            risk_score += 10
            print(f"MEDIUM RISK: Low participation ({analysis['participation_rate']*100:.1f}%)")
        else:
            print(f"OK: Participation rate {analysis['participation_rate']*100:.1f}%")

        analysis['risk_score'] = risk_score
        analysis['risk_level'] = (
            'CRITICAL' if risk_score >= 70 else
            'HIGH' if risk_score >= 50 else
            'MEDIUM' if risk_score >= 30 else
            'LOW'
        )

        print(f"\nOVERALL RISK SCORE: {risk_score}/100 ({analysis['risk_level']})")
        print(f"TREASURY AT RISK: ${analysis['treasury_at_risk']:,.0f}")

        return analysis

    def run_comprehensive_simulation(self) -> Dict[str, Any]:
        """Run all attack simulations and generate report."""
        results = {
            'security_analysis': self.analyze_governance_security(),
            'flash_loan_attack': self.simulate_flash_loan_attack(),
            'low_participation_attack': self.simulate_low_participation_attack(),
        }

        print("\n" + "=" * 60)
        print("SIMULATION SUMMARY")
        print("=" * 60)
        print(f"\nFlash Loan Attack: {'SUCCESSFUL' if results['flash_loan_attack']['attack_viable'] else 'BLOCKED'}")
        print(f"Low Participation Attack: {'VIABLE' if results['low_participation_attack']['attack_viable'] else 'NOT VIABLE'}")
        print(f"\nRisk Level: {results['security_analysis']['risk_level']}")

        if results['flash_loan_attack']['attack_viable']:
            print(f"\nCRITICAL: Protocol vulnerable to ${results['flash_loan_attack'].get('profit', 0):,.0f} theft")
            print("\nRECOMMENDATIONS:")
            print("  1. Implement flash loan protection (block voting with borrowed tokens)")
            print("  2. Use snapshot voting (voting power from proposal creation block)")
            print("  3. Increase timelock delay to allow community response")
            print("  4. Consider optimistic governance with veto periods")

        return results


def main():
    """Run governance attack simulations."""

    # Simulation 1: Vulnerable protocol (like Beanstalk pre-attack)
    print("\n" + "#" * 70)
    print("# SCENARIO 1: VULNERABLE PROTOCOL (Beanstalk-like)")
    print("#" * 70)

    vulnerable_sim = GovernanceAttackSimulation(
        total_voting_power=100_000_000,
        quorum=0.04,
        treasury=182_000_000,  # $182M like Beanstalk
        flash_loan_protected=False,
        snapshot_voting=False,
    )
    vulnerable_results = vulnerable_sim.run_comprehensive_simulation()

    # Simulation 2: Protected protocol
    print("\n" + "#" * 70)
    print("# SCENARIO 2: PROTECTED PROTOCOL")
    print("#" * 70)

    protected_sim = GovernanceAttackSimulation(
        total_voting_power=100_000_000,
        quorum=0.04,
        treasury=182_000_000,
        flash_loan_protected=True,
        snapshot_voting=True,
    )
    protected_results = protected_sim.run_comprehensive_simulation()

    print("\n" + "=" * 70)
    print("KEY INSIGHT FOR TRAIL OF BITS")
    print("=" * 70)
    print("""
Static analysis tools like Slither can verify:
  - vote() correctly tallies votes
  - execute() checks quorum
  - Flash loan repayment is enforced

But they CANNOT detect:
  - That atomic propose+vote+execute is possible
  - That timelock can be bypassed in edge cases
  - That low participation creates attack windows
  - The game theory of rational attackers

ABM reveals these EMERGENT vulnerabilities by modeling:
  - Attacker strategies and incentives
  - Defender reaction times
  - The interaction between mechanism design and behavior
    """)

    return {
        'vulnerable': vulnerable_results,
        'protected': protected_results,
    }


if __name__ == '__main__':
    main()
