import json
from dataclasses import dataclass
from decimal import ROUND_DOWN, Decimal, InvalidOperation
from pathlib import Path

from requests.exceptions import ConnectionError, Timeout
from web3 import Web3
from web3.exceptions import BadFunctionCallOutput, ContractLogicError

PROJECT_DIR = Path(__file__).resolve().parent.parent
MODULE_NAME = "InsurancePoolModule"
PENDING, PAID, REJECTED = range(3)
NO_CONNECTION = "Блокчейн не відповідає. Запустіть його командою npx hardhat node."
NO_CONTRACTS = "Блокчейн перезапущено, контрактів у ньому немає. Виконайте деплой ще раз."
ERRORS = {
    "Not owner": "Це може зробити лише власник пулу.",
    "Premium too small": "Внесок замалий. Мінімум 0,01 ETH.",
    "Not insured": "Спочатку зробіть внесок, тоді зможете подати заявку.",
    "Claim already pending": "Ваша попередня заявка ще чекає на рішення.",
    "Coverage exceeded": "Сума більша за ваше покриття. Зменште її або зробіть ще один внесок.",
    "Empty description": "Напишіть, що сталося.",
    "Invalid amount": "Сума має бути більшою за нуль.",
    "Insufficient pool balance": "У пулі поки замало грошей для цієї виплати.",
    "Claim already processed": "Цю заявку вже розглянули. Оновіть список.",
    "Claim not found": "Такої заявки немає. Оновіть список.",
    "Own claim": "Власну заявку схвалити не можна.",
    "Transfer failed": "Отримувач не може прийняти ETH.",
    "insufficient funds": "На вашому акаунті замало ETH.",
    "enough funds": "На вашому акаунті замало ETH.",
}


class BlockchainError(Exception):
    pass


class InvalidKeyError(BlockchainError):
    pass


@dataclass
class Claim:
    id: int
    claimant: str
    amount: int
    description: str
    status: int


@dataclass
class State:
    address: str
    is_owner: bool
    account_balance: int
    pool_balance: int
    total_premiums: int
    total_compensations: int
    premiums: int
    coverage: int
    min_premium: int
    max_premium: int
    coverage_multiplier: int
    claims: list[Claim]

    @property
    def own_pending_claim(self):
        for claim in self.claims:
            if claim.claimant == self.address and claim.status == PENDING:
                return claim
        return None

    @property
    def pending_count(self):
        return sum(claim.status == PENDING for claim in self.claims)


def parse_ether(text):
    try:
        amount = Decimal(text.strip().replace(",", "."))
    except InvalidOperation:
        raise BlockchainError("Введіть суму числом, наприклад 0,5.") from None
    if not amount.is_finite() or amount <= 0:
        raise BlockchainError("Сума має бути більшою за нуль.")
    if amount.as_tuple().exponent < -18 or amount > 10**12:
        raise BlockchainError("Ця сума завелика або має забагато знаків після коми.")
    return Web3.to_wei(amount, "ether")


def format_amount(wei, places=4):
    amount = Decimal(Web3.from_wei(wei, "ether"))
    step = Decimal(1).scaleb(-places)
    if 0 < amount < step:
        return "<" + f"{step:f}".replace(".", ",")
    text = f"{amount.quantize(step, ROUND_DOWN):,f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text.replace(",", "\u00a0").replace(".", ",")


def format_ether(wei, places=4):
    return f"{format_amount(wei, places)}\u00a0ETH"


def short_address(address):
    return f"{address[:6]}…{address[-4:]}"


def describe_error(error):
    if isinstance(error, BlockchainError):
        return str(error)
    if isinstance(error, (ConnectionError, Timeout)):
        return NO_CONNECTION
    if isinstance(error, BadFunctionCallOutput):
        return NO_CONTRACTS
    text = str(error)
    for reason, message in ERRORS.items():
        if reason.lower() in text.lower():
            return message
    if isinstance(error, ContractLogicError):
        return f"Контракт відхилив операцію: {text}"
    return f"Помилка: {text}"


class InsuranceClient:
    def __init__(self, url, private_key):
        self.w3 = Web3(Web3.HTTPProvider(url, request_kwargs={"timeout": 10}))
        if not self.w3.is_connected():
            raise BlockchainError(NO_CONNECTION)
        try:
            self.account = self.w3.eth.account.from_key(private_key)
        except Exception:
            raise InvalidKeyError("Ключ не підходить. Скопіюйте його повністю, разом із 0x.") from None
        addresses = self._load_addresses()
        self.pool = self._load_contract("InsurancePool", addresses)
        self.manager = self._load_contract("ClaimManager", addresses)
        self.min_premium = self.pool.functions.MIN_PREMIUM().call()
        self.max_premium = self.pool.functions.MAX_PREMIUM().call()
        self.coverage_multiplier = self.manager.functions.COVERAGE_MULTIPLIER().call()

    def _load_addresses(self):
        path = (
            PROJECT_DIR
            / "ignition"
            / "deployments"
            / f"chain-{self.w3.eth.chain_id}"
            / "deployed_addresses.json"
        )
        if not path.exists():
            raise BlockchainError("У цьому блокчейні ще немає контрактів. Виконайте деплой і спробуйте знову.")
        return json.loads(path.read_text(encoding="utf-8"))

    def _load_contract(self, name, addresses):
        address = addresses.get(f"{MODULE_NAME}#{name}")
        if address is None or not self.w3.eth.get_code(address):
            raise BlockchainError(NO_CONTRACTS)
        artifact = PROJECT_DIR / "artifacts" / "contracts" / f"{name}.sol" / f"{name}.json"
        abi = json.loads(artifact.read_text(encoding="utf-8"))["abi"]
        return self.w3.eth.contract(address=address, abi=abi)

    def get_state(self):
        address = self.account.address
        pool = self.pool.functions
        manager = self.manager.functions
        with self.w3.batch_requests() as batch:
            batch.add(manager.owner())
            batch.add(self.w3.eth.get_balance(address))
            batch.add(pool.getBalance())
            batch.add(pool.totalPremiums())
            batch.add(pool.totalCompensations())
            batch.add(pool.premiums(address))
            batch.add(manager.getAvailableCoverage(address))
            batch.add(manager.getClaims())
            (
                owner,
                account_balance,
                pool_balance,
                total_premiums,
                total_compensations,
                premiums,
                coverage,
                claims,
            ) = batch.execute()
        return State(
            address=address,
            is_owner=owner == address,
            account_balance=account_balance,
            pool_balance=pool_balance,
            total_premiums=total_premiums,
            total_compensations=total_compensations,
            premiums=premiums,
            coverage=coverage,
            min_premium=self.min_premium,
            max_premium=self.max_premium,
            coverage_multiplier=self.coverage_multiplier,
            claims=[Claim(i, *claim) for i, claim in enumerate(claims)],
        )

    def pay_premium(self, amount):
        return self._send(self.pool.functions.payPremium(), amount)

    def submit_claim(self, amount, description):
        return self._send(self.manager.functions.submitClaim(amount, description))

    def approve_claim(self, claim_id):
        return self._send(self.manager.functions.approveClaim(claim_id))

    def reject_claim(self, claim_id):
        return self._send(self.manager.functions.rejectClaim(claim_id))

    def _send(self, function, value=0):
        if not self.w3.eth.get_code(function.address):
            raise BlockchainError(NO_CONTRACTS)
        address = self.account.address
        transaction = function.build_transaction(
            {
                "from": address,
                "value": value,
                "nonce": self.w3.eth.get_transaction_count(address),
                "chainId": self.w3.eth.chain_id,
            }
        )
        signed = self.account.sign_transaction(transaction)
        tx_hash = self.w3.eth.send_raw_transaction(signed.raw_transaction)
        receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash, timeout=60)
        if receipt["status"] != 1:
            raise BlockchainError("Транзакцію відхилено блокчейном.")
        return Web3.to_hex(tx_hash)
