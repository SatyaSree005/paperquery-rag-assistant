# Deploying PaperQuery to AWS

GitHub Actions tests the code, builds the Docker image, pushes it to Amazon ECR, and tells one EC2 instance to run it.

```
pull request to main  ->  test  ->  docker-build (no push, no AWS access)
push to main          ->  test  ->  build-and-push (ECR)  ->  deploy (EC2, through SSM)
```

- No AWS keys are stored in GitHub. Each run gets a short-lived AWS login through OIDC.
- No SSH. GitHub sends the deploy command through AWS Systems Manager (SSM), and port 22 stays closed.
- If the new version does not answer on `/metrics` within 120 seconds, the previous image is started again and the job fails.

**Cost:** about $21 a month in `us-east-1` if it runs all the time (`t3.small` about $15, public IPv4 about $3.70, 30 GB disk about $2.40).
These are approximate on-demand prices, so check the [EC2](https://aws.amazon.com/ec2/pricing/on-demand/) and [EBS](https://aws.amazon.com/ebs/pricing/) pricing pages.
Stop the instance when you are not using it, and run the [teardown](#teardown) when you are finished.

**Order matters.** Open a pull request first: it runs the tests and the Docker build and needs no AWS setup.
Then do steps 0 to 7. Merge last, because merging to `main` starts the first deploy.

## 0. Open CloudShell and set the variables

Run all commands in [AWS CloudShell](https://console.aws.amazon.com/cloudshell/). It is a Linux terminal in the browser that is already logged in to your account.
Set `BRANCH` to the branch that contains these files.

```bash
cat > ~/paperquery-vars.sh <<'EOF'
export AWS_REGION=us-east-1
export AWS_DEFAULT_REGION=$AWS_REGION
export AWS_PAGER=""
export GH_REPO=SatyaSree005/paperquery-rag-assistant
export BRANCH=add-guardrails-and-evaluation
export ECR_REPOSITORY=paperquery
export AWS_ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
export ECR_ARN=arn:aws:ecr:$AWS_REGION:$AWS_ACCOUNT_ID:repository/$ECR_REPOSITORY
EOF
source ~/paperquery-vars.sh
echo "Account $AWS_ACCOUNT_ID in $AWS_REGION"
git clone --depth 1 --branch "$BRANCH" "https://github.com/$GH_REPO.git" ~/paperquery
```

If CloudShell disconnects, run `source ~/paperquery-vars.sh` again before you continue.

## 1. Create the ECR repository

```bash
aws ecr create-repository --repository-name "$ECR_REPOSITORY"
aws ecr put-lifecycle-policy --repository-name "$ECR_REPOSITORY" \
  --lifecycle-policy-text "file://$HOME/paperquery/deploy/ecr-lifecycle-policy.json"
```

The policy keeps the last 5 tagged images and removes untagged ones after a day.

## 2. Create the role for the EC2 instance

It can be managed by SSM and can pull images from this one ECR repository.

```bash
cat > ~/ec2-trust.json <<'EOF'
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": { "Service": "ec2.amazonaws.com" },
      "Action": "sts:AssumeRole"
    }
  ]
}
EOF
cat > ~/ec2-ecr-pull.json <<EOF
{
  "Version": "2012-10-17",
  "Statement": [
    { "Effect": "Allow", "Action": "ecr:GetAuthorizationToken", "Resource": "*" },
    {
      "Effect": "Allow",
      "Action": ["ecr:BatchCheckLayerAvailability", "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"],
      "Resource": "$ECR_ARN"
    }
  ]
}
EOF
aws iam create-role --role-name paperquery-ec2 --assume-role-policy-document "file://$HOME/ec2-trust.json"
aws iam attach-role-policy --role-name paperquery-ec2 \
  --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore
aws iam put-role-policy --role-name paperquery-ec2 --policy-name ecr-pull \
  --policy-document "file://$HOME/ec2-ecr-pull.json"
aws iam create-instance-profile --instance-profile-name paperquery-ec2
aws iam add-role-to-instance-profile --instance-profile-name paperquery-ec2 --role-name paperquery-ec2
```

## 3. Launch the instance

Open <https://checkip.amazonaws.com> **on your laptop** and put that address in `MY_IP`. CloudShell has a different address.

> **Only your address can reach port 8000.** The API has no login. Anyone who can reach it can use up your Groq quota and add documents to your Pinecone index, so do not open it to `0.0.0.0/0`.

```bash
MY_IP=203.0.113.10   # <- replace with your laptop's address

VPC_ID=$(aws ec2 describe-vpcs --filters Name=is-default,Values=true --query 'Vpcs[0].VpcId' --output text)
SG_ID=$(aws ec2 create-security-group --group-name paperquery --description "PaperQuery API" \
  --vpc-id "$VPC_ID" --query GroupId --output text)
aws ec2 authorize-security-group-ingress --group-id "$SG_ID" --protocol tcp --port 8000 --cidr "$MY_IP/32"
```

This script runs once, on the first boot. It adds 4 GB of swap and installs Docker and the AWS CLI.
The app peaked at about 1 GB of memory when answering questions in a local test, so 2 GB of RAM is enough for normal use. The swap is there for big uploads.

```bash
cat > ~/user-data.sh <<'EOF'
#!/bin/bash
set -eux
fallocate -l 4G /swapfile
chmod 600 /swapfile
mkswap /swapfile
swapon /swapfile
echo '/swapfile none swap sw 0 0' >> /etc/fstab

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y docker.io docker-compose-v2 curl unzip
systemctl enable --now docker

curl -fsSL https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip -o /tmp/awscliv2.zip
unzip -q /tmp/awscliv2.zip -d /tmp
/tmp/aws/install

install -d -m 700 /opt/paperquery
install -m 600 /dev/null /opt/paperquery/.env
EOF
```

```bash
AMI_ID=$(aws ssm get-parameter \
  --name /aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id \
  --query Parameter.Value --output text)
EC2_INSTANCE_ID=$(aws ec2 run-instances \
  --image-id "$AMI_ID" \
  --instance-type t3.small \
  --credit-specification CpuCredits=standard \
  --iam-instance-profile Name=paperquery-ec2 \
  --security-group-ids "$SG_ID" \
  --associate-public-ip-address \
  --metadata-options HttpTokens=required,HttpPutResponseHopLimit=1 \
  --block-device-mappings '[{"DeviceName":"/dev/sda1","Ebs":{"VolumeSize":30,"VolumeType":"gp3","Encrypted":true,"DeleteOnTermination":true}}]' \
  --tag-specifications 'ResourceType=instance,Tags=[{Key=Name,Value=paperquery}]' \
  --user-data "file://$HOME/user-data.sh" \
  --query 'Instances[0].InstanceId' --output text)
echo "export SG_ID=$SG_ID EC2_INSTANCE_ID=$EC2_INSTANCE_ID" >> ~/paperquery-vars.sh
echo "$EC2_INSTANCE_ID"
```

- If it says the instance profile is invalid, wait 15 seconds and run this last block again. New IAM roles take a moment to appear.
- `standard` credits mean AWS slows the CPU when the credits run out, instead of charging extra. A new `t3` instance starts with no credits, so its first minutes are slow.
- The hop limit of 1 stops the app container from using the instance's AWS role.

Wait 3 to 5 minutes, then check that SSM can see the instance. This must print `Online`:

```bash
aws ssm describe-instance-information --filters "Key=InstanceIds,Values=$EC2_INSTANCE_ID" \
  --query 'InstanceInformationList[0].PingStatus' --output text
```

## 4. Put the API keys on the instance

Open a shell on the instance:

```bash
aws ssm start-session --target "$EC2_INSTANCE_ID"
```

Inside that shell, check that the first-boot script has finished, then edit the file:

```bash
cloud-init status --wait          # must say: status: done
free -h                           # must show 4.0Gi of swap
sudo nano /opt/paperquery/.env    # add the two lines below, save with Ctrl+O and Enter, exit with Ctrl+X
sudo chmod 600 /opt/paperquery/.env
exit
```

```
GROQ_API_KEY=your_groq_key_here
PINECONE_API_KEY=your_pinecone_key_here
```

Type the keys in this session only. Do not send them with `aws ssm send-command`, because SSM keeps a history of those commands.

## 5. Let GitHub Actions log in to AWS

Create the OIDC provider. If AWS answers `EntityAlreadyExists`, your account already has it, so continue.

```bash
aws iam create-open-id-connect-provider \
  --url https://token.actions.githubusercontent.com --client-id-list sts.amazonaws.com
```

Look up the numeric IDs of the GitHub repository and its owner:

```bash
read -r GH_REPO_ID GH_OWNER_ID < <(curl -fsSL "https://api.github.com/repos/$GH_REPO" | jq -r '"\(.id) \(.owner.id)"')
echo "repo $GH_REPO_ID, owner $GH_OWNER_ID"
```

GitHub repositories created after 15 July 2026 identify themselves with these IDs (`repo:owner@id/name@id:...`). Older ones use only the names.
The trust policy lists both forms, so it works either way. It accepts only this repository, only from `main`, and only the build job or the `production` environment.

```bash
OWNER=${GH_REPO%%/*}; NAME=${GH_REPO##*/}
SUB_NEW="repo:$OWNER@$GH_OWNER_ID/$NAME@$GH_REPO_ID"
SUB_OLD="repo:$GH_REPO"
OIDC=token.actions.githubusercontent.com

cat > ~/github-trust.json <<EOF
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": { "Federated": "arn:aws:iam::$AWS_ACCOUNT_ID:oidc-provider/$OIDC" },
      "Action": "sts:AssumeRoleWithWebIdentity",
      "Condition": {
        "StringEquals": {
          "$OIDC:aud": "sts.amazonaws.com",
          "$OIDC:repository_id": "$GH_REPO_ID",
          "$OIDC:ref": "refs/heads/main",
          "$OIDC:sub": [
            "$SUB_NEW:ref:refs/heads/main",
            "$SUB_NEW:environment:production",
            "$SUB_OLD:ref:refs/heads/main",
            "$SUB_OLD:environment:production"
          ]
        }
      }
    }
  ]
}
EOF
cat > ~/github-permissions.json <<EOF
{
  "Version": "2012-10-17",
  "Statement": [
    { "Effect": "Allow", "Action": "ecr:GetAuthorizationToken", "Resource": "*" },
    {
      "Effect": "Allow",
      "Action": [
        "ecr:BatchCheckLayerAvailability",
        "ecr:BatchGetImage",
        "ecr:CompleteLayerUpload",
        "ecr:GetDownloadUrlForLayer",
        "ecr:InitiateLayerUpload",
        "ecr:PutImage",
        "ecr:UploadLayerPart"
      ],
      "Resource": "$ECR_ARN"
    },
    {
      "Effect": "Allow",
      "Action": "ssm:SendCommand",
      "Resource": [
        "arn:aws:ssm:$AWS_REGION::document/AWS-RunShellScript",
        "arn:aws:ec2:$AWS_REGION:$AWS_ACCOUNT_ID:instance/$EC2_INSTANCE_ID"
      ]
    },
    { "Effect": "Allow", "Action": "ssm:GetCommandInvocation", "Resource": "*" }
  ]
}
EOF
aws iam create-role --role-name paperquery-github --assume-role-policy-document "file://$HOME/github-trust.json"
aws iam put-role-policy --role-name paperquery-github --policy-name deploy \
  --policy-document "file://$HOME/github-permissions.json"
```

This role can run any command as root on this one instance, which is how SSM deploys work. So protect `main`: whoever can push to it controls the instance.

## 6. Add the GitHub repository variables

Print the values:

```bash
echo "AWS_REGION       $AWS_REGION"
echo "AWS_ROLE_ARN     arn:aws:iam::$AWS_ACCOUNT_ID:role/paperquery-github"
echo "ECR_REPOSITORY   $ECR_REPOSITORY"
echo "EC2_INSTANCE_ID  $EC2_INSTANCE_ID"
```

In GitHub, open **Settings > Secrets and variables > Actions > Variables** and add these four as **repository variables**. They are not secrets.

## 7. Create the `production` environment

In GitHub, open **Settings > Environments > New environment** and name it `production`.
Under **Deployment branches and tags**, choose **Selected branches and tags** and add `main`.
Optional: add yourself as a required reviewer, and every deploy will wait for your approval.

## 8. Deploy and check

Merge the pull request into `main` and watch the run in the **Actions** tab. To deploy again without a new commit, use **Run workflow** on `main`.

Then get the address from CloudShell and open it on your laptop:

```bash
aws ec2 describe-instances --instance-ids "$EC2_INSTANCE_ID" \
  --query 'Reservations[0].Instances[0].PublicIpAddress' --output text
# on your laptop:  http://<address>:8000/metrics  and  http://<address>:8000/docs
```

- To use the Streamlit app with it, set `API_URL` in `client/config.py` to `http://<address>:8000` on your laptop.
- The first question is slower, because the embedding model is downloaded once and kept in the `hf_cache` volume.
- `/metrics` answering proves that the app started and reached Pinecone. It does not check the Groq key, so ask one real question too.
- The connection is plain HTTP. Add HTTPS and a login before you share it with anyone.

## Everyday tasks

```bash
# Shell on the instance; then: sudo docker ps / sudo docker logs --tail 50 paperquery / free -h
aws ssm start-session --target "$EC2_INSTANCE_ID"

# Stop and start, to save money. The public address changes after a start.
aws ec2 stop-instances --instance-ids "$EC2_INSTANCE_ID"
aws ec2 start-instances --instance-ids "$EC2_INSTANCE_ID"
```

To go back to an older version by hand, run this on the instance with any commit that is still in ECR:

```bash
sudo AWS_REGION=us-east-1 \
  IMAGE_URI=<account id>.dkr.ecr.us-east-1.amazonaws.com/paperquery:<commit sha> \
  bash /opt/paperquery/remote-deploy.sh
```

| Problem | Likely cause |
|---|---|
| `Not authorized to perform sts:AssumeRoleWithWebIdentity` | The run is not on `main`, or the IDs in the trust policy are wrong. Repeat step 5. |
| `InvalidInstanceId` when sending the command | The instance is stopped, or SSM is not `Online` yet. |
| `/opt/paperquery/.env is missing or empty` | Step 4 was skipped. |
| The deploy fails and the logs show a Pinecone error | The app connects to Pinecone when it starts, so a wrong key stops it. |
| Docker shows `unhealthy` during a big upload | The app handles one request at a time and cannot answer the health check meanwhile. It recovers by itself. |
| The page does not load from your laptop | Your address changed. Add the new one to the security group. |

If a deploy fails, the last 50 log lines are printed in the Actions log. This repository is public, so anyone can read them.

## Teardown

This deletes everything created above. The Pinecone index is not touched.

```bash
source ~/paperquery-vars.sh
aws ec2 terminate-instances --instance-ids "$EC2_INSTANCE_ID"
aws ec2 wait instance-terminated --instance-ids "$EC2_INSTANCE_ID"
aws ec2 delete-security-group --group-id "$SG_ID"

aws ecr delete-repository --repository-name "$ECR_REPOSITORY" --force

aws iam remove-role-from-instance-profile --instance-profile-name paperquery-ec2 --role-name paperquery-ec2
aws iam delete-instance-profile --instance-profile-name paperquery-ec2
aws iam detach-role-policy --role-name paperquery-ec2 \
  --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore
aws iam delete-role-policy --role-name paperquery-ec2 --policy-name ecr-pull
aws iam delete-role --role-name paperquery-ec2

aws iam delete-role-policy --role-name paperquery-github --policy-name deploy
aws iam delete-role --role-name paperquery-github

# Only if no other project in this account uses GitHub OIDC:
aws iam delete-open-id-connect-provider \
  --open-id-connect-provider-arn "arn:aws:iam::$AWS_ACCOUNT_ID:oidc-provider/token.actions.githubusercontent.com"
```

Also delete the four GitHub variables. Otherwise the next push to `main` will try to deploy and fail.
