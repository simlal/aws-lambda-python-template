import json
import os
from pathlib import Path
from typing import Optional

import boto3
from botocore.exceptions import ClientError, NoCredentialsError, PartialCredentialsError

from utils.logger import configure_logger

logger = configure_logger(Path(__file__).stem)


# Singleton pattern to avoid multiple instances
class SecretsManagerWrapper:
    _instance = None

    def __new__(cls, *args, **kwargs):  # noqa ARG004
        if cls._instance is None:
            logger.debug("Creating new instance of SecretsManagerWrapper")
            cls._instance = super(SecretsManagerWrapper, cls).__new__(cls)
        return cls._instance

    def __init__(
        self,
        aws_secret_names_str: Optional[str] = None,
        aws_region_name: Optional[str] = None,
    ) -> None:
        if not hasattr(self, "_initialized"):
            logger.debug("Initializing SecretsManagerWrapper")
            self.aws_secret_names: list[str] = self._parse_aws_secret_names_str(
                aws_secret_names_str or os.getenv("AWS_SECRET_NAMES", "")
            )
            self.aws_region_name = aws_region_name or os.getenv("AWS_REGION_NAME", "ca-central-1")
            self._secrets = self._get_aws_secrets()
            self._initialized = True

    @property
    def secrets(self) -> dict:
        return self._secrets

    def _parse_aws_secret_names_str(self, aws_secret_names_str: Optional[str]) -> list[str]:
        # Get the secret_names from env var
        if aws_secret_names_str is None or aws_secret_names_str == "":
            aws_secret_names_str = os.getenv("AWS_SECRET_NAMES", "")
            if aws_secret_names_str == "":
                return []

        # Split the comma separated string into a list
        aws_secret_names_list = aws_secret_names_str.split(",")
        aws_secret_names_list = [name.strip() for name in aws_secret_names_list]
        return aws_secret_names_list

    def _get_aws_secrets(self):
        """
        Retrieve all secrets from AWS Secrets Manager
        """
        logger.info(
            "Trying to get secrets from AWS Secrets Manager using the environment "
            + "'AWS_REGION_NAME' and 'AWS_SECRET_NAMES' if provided..."
        )
        try:
            session = boto3.Session()
            client = session.client(service_name="secretsmanager", region_name=self.aws_region_name)
        except NoCredentialsError as e:
            logger.error(f"No AWS credentials found: {e}")
            raise NoCredentialsError from e
        except PartialCredentialsError as e:
            logger.error(f"Partial AWS credentials found: {e}")
            raise PartialCredentialsError from e
        except Exception as e:
            logger.error(f"An error occurred when trying to create a boto3 client: {e}")
            raise Exception from e

        secrets = {}
        for secret_name in self.aws_secret_names:
            try:
                get_secret_val_resp = client.get_secret_value(SecretId=secret_name)

            except ClientError as e:
                if e.response["Error"]["Code"] == "ResourceNotFoundException":
                    logger.error("The requested secret " + secret_name + " was not found")
                elif e.response["Error"]["Code"] == "InvalidRequestException":
                    logger.error("The request was invalid due to:", e)
                elif e.response["Error"]["Code"] == "InvalidParameterException":
                    logger.error("The request had invalid params:", e)
                elif e.response["Error"]["Code"] == "DecryptionFailure":
                    logger.error(
                        "The requested secret can't be decrypted using the provided KMS key:",
                        e,
                    )
                elif e.response["Error"]["Code"] == "InternalServiceError":
                    logger.error("An error occurred on service side:", e)
                raise
            if "SecretString" in get_secret_val_resp:
                text_secret_data = get_secret_val_resp["SecretString"]
                for secret_key, secret_val in json.loads(text_secret_data).items():
                    secrets[secret_key] = secret_val

            if "SecretBinary" in get_secret_val_resp:
                binary_secret_data = get_secret_val_resp["SecretBinary"]
                for secret_key, secret_val in json.loads(binary_secret_data).items():
                    secrets[secret_key] = secret_val

        return secrets
