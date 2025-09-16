#!/bin/bash

# Function to display usage
usage() {
  echo "Usage: $0 -p <PARAMETER_OVERRIDES>"
  echo ""
  echo "Required Options:"
  echo "  -p Parameter overrides file with required configs and secrets"
  exit 1
}

check_required_files() {
  local basedir="$1"
  CLOUD_FORMATION_TEMPLATE_FILE="${basedir}/ecr-lambda-stack.yaml"
  if [[ ! -f "$CLOUD_FORMATION_TEMPLATE_FILE" ]]; then
    echo "Cannot find CloudFormation template file: $CLOUD_FORMATION_TEMPLATE_FILE"
    echo "Exiting..."
    exit 1
  fi

  PARAMETER_OVERRIDES_FILE="${basedir}/$PARAMETER_OVERRIDES"
  if [[ ! -f "$PARAMETER_OVERRIDES_FILE" ]]; then
    echo "Cannot find parameter-overrides file: $PARAMETER_OVERRIDES_FILE"
    echo "Exiting..."
    exit 1
  fi
}

validate_stack_name_from_lambda_basename() {
  LAMBDA_FUNCTION_BASENAME=$(jq -r '.[] | select(.ParameterKey=="LambdaFunctionBaseName") | .ParameterValue' "$PARAMETER_OVERRIDES_FILE")
  if [[ "$LAMBDA_FUNCTION_BASENAME" == "templateTest" ]]; then
    echo "'LambdaFunctionBaseName' parameter in $PARAMETER_OVERRIDES_FILE has not been changed from default."
    echo "Use a basename for the lambda without the '_dev' or '_prod' suffix. Example: LambdaFunctionBaseName"
    exit 1
  fi
}

validate_ecr_repo_name() {
  # Invalidate ECR_REPO_NAME with slashes
  ECR_REPO_NAME=$(jq -r '.[] | select(.ParameterKey=="EcrRepoName") | .ParameterValue' "$PARAMETER_OVERRIDES_FILE")
  if [[ "$ECR_REPO_NAME" == */* ]]; then
    echo "ECR_REPO_NAME cannot containt '/' for CloudFormation"
    exit 1
  fi

}

# Parse command line arguments
while getopts ":p:" opt; do
  case $opt in
  p)
    PARAMETER_OVERRIDES=$OPTARG
    ;;
  \?)
    echo "Invalid option: -$OPTARG" >&2
    usage
    ;;
  :)
    echo "Option -$OPTARG requires an argument." >&2
    usage
    ;;
  esac
done

# Check if required parameters are set
REQUIRED_PARAMS=(PARAMETER_OVERRIDES)
for req_param in "${REQUIRED_PARAMS[@]}"; do
  if [ -z "${!req_param}" ]; then
    echo "Error: $req_param is not set."
    usage
  fi
done

# Require cloudformation template and parameter-overrides files
BASEDIR=$(dirname "$0")
check_required_files "$BASEDIR"

# Validate that PARAMETER_OVERRIDES lambda func basename is changed from default to use for stack name
validate_stack_name_from_lambda_basename
STACK_NAME="ecr-lambda-$LAMBDA_FUNCTION_BASENAME-stack"

validate_ecr_repo_name

if # Deploy CloudFormation stack
  ! aws cloudformation deploy \
    --template-file "$CLOUD_FORMATION_TEMPLATE_FILE" \
    --stack-name "$STACK_NAME" \
    --parameter-overrides "file://$PARAMETER_OVERRIDES_FILE" \
    --capabilities CAPABILITY_NAMED_IAM
then
  echo "Something went wrong with creation of ECR and Lambda related ressources through CloudFormation"
  exit 1
fi

echo "Done creating ECR ($ECR_REPO_NAME) and Lambda ($LAMBDA_FUNCTION_BASENAME) ressources using CloudFormation."
echo "Now make a push with a real image for either the dev or prod environment!"
