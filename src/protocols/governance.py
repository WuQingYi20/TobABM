"""
Governance Module - Simulates DAO governance mechanics.

Key for demonstrating:
- Flash loan voting attacks (Beanstalk)
- Low participation takeovers
- Timelock bypass vulnerabilities
"""

from typing import Dict, Any, List, Optional, Tuple
from dataclasses import dataclass, field
from enum import Enum
import numpy as np


class ProposalState(Enum):
    PENDING = "pending"
    ACTIVE = "active"
    SUCCEEDED = "succeeded"
    DEFEATED = "defeated"
    EXECUTED = "executed"
    CANCELLED = "cancelled"


@dataclass
class Proposal:
    id: int
    proposer: int
    action: str
    target: Any
    amount: float = 0.0
    description: str = ""
    state: ProposalState = ProposalState.PENDING
    for_votes: float = 0.0
    against_votes: float = 0.0
    created_block: int = 0
    voting_end_block: int = 0
    execution_time: int = 0
    voters: Dict[int, str] = field(default_factory=dict)


class GovernanceModule:
    """
    Simulates DAO governance with:
    - Proposal submission
    - Token-weighted voting
    - Timelock delays
    - Quorum requirements

    Critical vulnerabilities modeled:
    1. Flash loan voting (get tokens, vote, return in same tx)
    2. Low participation attacks
    3. Timelock bypass conditions
    """

    def __init__(
        self,
        total_voting_power: float = 1000000.0,
        quorum_threshold: float = 0.04,  # 4% quorum like many DAOs
        voting_period: int = 17280,      # ~3 days in blocks
        timelock_delay: int = 172800,    # ~2 days in seconds
        proposal_threshold: float = 0.01, # 1% needed to propose
        treasury_balance: float = 10000000.0
    ):
        self.total_voting_power = total_voting_power
        self.quorum_threshold = quorum_threshold
        self.voting_period = voting_period
        self.timelock_delay = timelock_delay
        self.proposal_threshold = proposal_threshold
        self.treasury_balance = treasury_balance

        # State
        self.proposals: Dict[int, Proposal] = {}
        self.next_proposal_id = 1
        self.current_block = 0
        self.token_holders: Dict[int, float] = {}  # user_id -> voting power
        self.delegations: Dict[int, int] = {}      # delegator -> delegate

        # Vulnerability flags (for testing)
        self.flash_loan_protection = False  # If True, blocks flash loan voting
        self.snapshot_voting = False        # If True, uses snapshot for voting power

    def get_voting_power(self, user_id: int, snapshot_block: Optional[int] = None) -> float:
        """
        Get voting power for a user.

        If snapshot_voting is enabled, uses power at snapshot_block.
        Otherwise, uses current power (vulnerable to flash loans).
        """
        if self.snapshot_voting and snapshot_block is not None:
            # Would query historical balance - simplified here
            return self.token_holders.get(user_id, 0.0)

        # Current balance - vulnerable to manipulation
        return self.token_holders.get(user_id, 0.0)

    def get_active_participation(self) -> float:
        """
        Calculate what fraction of tokens are actively voting.

        Low participation creates attack windows.
        """
        if not self.proposals:
            return 0.0

        # Look at recent proposals
        active_proposals = [p for p in self.proposals.values()
                          if p.state == ProposalState.ACTIVE]

        if not active_proposals:
            return 0.1  # Default assumption

        total_votes = sum(p.for_votes + p.against_votes for p in active_proposals)
        return total_votes / (self.total_voting_power * len(active_proposals))

    def submit_proposal(
        self,
        proposer: int,
        action: str,
        target: Any,
        amount: float = 0.0,
        description: str = ""
    ) -> int:
        """
        Submit a governance proposal.

        Returns proposal ID or -1 if failed.
        """
        # Check proposer has enough tokens
        proposer_power = self.get_voting_power(proposer)
        required = self.total_voting_power * self.proposal_threshold

        # NOTE: Flash loan vulnerability - if proposer just got tokens,
        # they can still propose if no snapshot protection
        if proposer_power < required and self.snapshot_voting:
            return -1

        proposal = Proposal(
            id=self.next_proposal_id,
            proposer=proposer,
            action=action,
            target=target,
            amount=amount,
            description=description,
            state=ProposalState.ACTIVE,
            created_block=self.current_block,
            voting_end_block=self.current_block + self.voting_period,
        )

        self.proposals[proposal.id] = proposal
        self.next_proposal_id += 1

        return proposal.id

    def vote(
        self,
        voter: int,
        proposal_id: int,
        voting_power: float,
        vote: str  # 'yes' or 'no'
    ) -> bool:
        """
        Cast a vote on a proposal.

        CRITICAL VULNERABILITY:
        If flash_loan_protection is False and snapshot_voting is False,
        an attacker can:
        1. Flash loan tokens
        2. Vote with borrowed tokens
        3. Return tokens
        All in one transaction!
        """
        proposal = self.proposals.get(proposal_id)
        if not proposal or proposal.state != ProposalState.ACTIVE:
            return False

        # Check voting period
        if self.current_block > proposal.voting_end_block:
            return False

        # Check if already voted
        if voter in proposal.voters:
            return False

        # Flash loan protection check
        if self.flash_loan_protection:
            actual_power = self.get_voting_power(voter, proposal.created_block)
            voting_power = min(voting_power, actual_power)

        # Record vote
        if vote == 'yes':
            proposal.for_votes += voting_power
        else:
            proposal.against_votes += voting_power

        proposal.voters[voter] = vote

        return True

    def check_proposal_state(self, proposal_id: int) -> ProposalState:
        """Update and return proposal state."""
        proposal = self.proposals.get(proposal_id)
        if not proposal:
            return ProposalState.CANCELLED

        if proposal.state != ProposalState.ACTIVE:
            return proposal.state

        # Check if voting period ended
        if self.current_block <= proposal.voting_end_block:
            return ProposalState.ACTIVE

        # Voting ended - determine outcome
        total_votes = proposal.for_votes + proposal.against_votes
        quorum_votes = self.total_voting_power * self.quorum_threshold

        if total_votes < quorum_votes:
            proposal.state = ProposalState.DEFEATED
        elif proposal.for_votes > proposal.against_votes:
            proposal.state = ProposalState.SUCCEEDED
            proposal.execution_time = self.current_block + self.timelock_delay
        else:
            proposal.state = ProposalState.DEFEATED

        return proposal.state

    def can_bypass_timelock(self) -> bool:
        """
        Check if timelock can be bypassed.

        Some protocols have emergency functions that skip timelock.
        This is a common vulnerability.
        """
        # Simulated vulnerability - 10% chance of bypass existing
        return np.random.random() < 0.1

    def execute_proposal(self, proposal_id: int) -> Tuple[bool, float]:
        """
        Execute a successful proposal.

        Returns (success, amount_transferred).
        """
        proposal = self.proposals.get(proposal_id)
        if not proposal:
            return False, 0.0

        # Check state
        self.check_proposal_state(proposal_id)
        if proposal.state != ProposalState.SUCCEEDED:
            return False, 0.0

        # Check timelock (unless bypassed)
        if not self.can_bypass_timelock():
            if self.current_block < proposal.execution_time:
                return False, 0.0

        # Execute based on action type
        amount = 0.0

        if proposal.action == 'drain_treasury' or proposal.action == 'transfer_treasury':
            amount = min(proposal.amount or self.treasury_balance, self.treasury_balance)
            self.treasury_balance -= amount

        proposal.state = ProposalState.EXECUTED

        return True, amount

    def advance_block(self, blocks: int = 1):
        """Advance the blockchain by N blocks."""
        self.current_block += blocks

    def simulate_flash_loan_attack(
        self,
        attacker_id: int,
        loan_amount: float
    ) -> Dict[str, Any]:
        """
        Simulate a complete flash loan governance attack.

        This demonstrates the Beanstalk attack pattern.
        """
        results = {
            'attack_possible': False,
            'reason': '',
            'profit': 0.0,
        }

        # Step 1: Check if attack is viable
        quorum_needed = self.total_voting_power * self.quorum_threshold

        if loan_amount < quorum_needed:
            results['reason'] = 'Insufficient loan amount for quorum'
            return results

        if self.flash_loan_protection:
            results['reason'] = 'Flash loan protection enabled'
            return results

        if self.snapshot_voting:
            results['reason'] = 'Snapshot voting prevents flash loan attacks'
            return results

        # Step 2: Temporarily grant voting power (simulating flash loan)
        original_power = self.token_holders.get(attacker_id, 0.0)
        self.token_holders[attacker_id] = loan_amount

        # Step 3: Submit malicious proposal
        proposal_id = self.submit_proposal(
            proposer=attacker_id,
            action='drain_treasury',
            target=attacker_id,
            amount=self.treasury_balance
        )

        if proposal_id < 0:
            self.token_holders[attacker_id] = original_power
            results['reason'] = 'Could not submit proposal'
            return results

        # Step 4: Vote with flash loaned tokens
        vote_success = self.vote(
            voter=attacker_id,
            proposal_id=proposal_id,
            voting_power=loan_amount,
            vote='yes'
        )

        # Step 5: Fast-forward past voting period
        self.advance_block(self.voting_period + 1)

        # Step 6: Check if proposal succeeded
        state = self.check_proposal_state(proposal_id)

        if state == ProposalState.SUCCEEDED:
            # Check if can execute immediately
            if self.timelock_delay == 0 or self.can_bypass_timelock():
                success, drained = self.execute_proposal(proposal_id)
                if success:
                    results['attack_possible'] = True
                    results['profit'] = drained
                    results['reason'] = 'Treasury drained via flash loan attack'
            else:
                results['attack_possible'] = False
                results['reason'] = f'Timelock delay of {self.timelock_delay} blocks prevents immediate execution'
        else:
            results['reason'] = 'Proposal did not pass'

        # Restore original state
        self.token_holders[attacker_id] = original_power

        return results

    def get_statistics(self) -> Dict[str, Any]:
        """Get governance statistics."""
        return {
            'total_voting_power': self.total_voting_power,
            'quorum_threshold': self.quorum_threshold,
            'active_participation': self.get_active_participation(),
            'treasury_balance': self.treasury_balance,
            'total_proposals': len(self.proposals),
            'flash_loan_protected': self.flash_loan_protection,
            'snapshot_voting': self.snapshot_voting,
            'timelock_delay': self.timelock_delay,
        }
