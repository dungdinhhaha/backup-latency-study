$ErrorActionPreference = 'Stop'
$prof = 'default'
$reg = 'ap-southeast-1'
$vpc = 'vpc-REPLACE_ME'
$tags = 'Key=Project,Value=isolation-lab'
$myip = (Invoke-RestMethod -Uri 'https://checkip.amazonaws.com').Trim()

$sg = aws ec2 create-security-group --group-name shop-lab-sg --description 'shop backup lab' --vpc-id $vpc --tag-specifications "ResourceType=security-group,Tags=[{$tags}]" --profile $prof --region $reg --query GroupId --output text
aws ec2 authorize-security-group-ingress --group-id $sg --protocol tcp --port 22 --cidr "$myip/32" --profile $prof --region $reg | Out-Null
aws ec2 authorize-security-group-ingress --group-id $sg --protocol tcp --port 8080 --source-group $sg --profile $prof --region $reg | Out-Null
aws ec2 authorize-security-group-ingress --group-id $sg --protocol tcp --port 22 --source-group $sg --profile $prof --region $reg | Out-Null

$pem = Join-Path $PSScriptRoot 'shop-lab.pem'
aws ec2 create-key-pair --key-name shop-lab --key-type ed25519 --tag-specifications "ResourceType=key-pair,Tags=[{$tags}]" --query KeyMaterial --output text --profile $prof --region $reg | Out-File -Encoding ascii $pem
icacls $pem /inheritance:r /grant:r "$($env:USERNAME):R" | Out-Null

$ami = 'ami-0a19153ceae6156c2'
foreach ($name in 'shop-server', 'shop-loadgen') {
    aws ec2 run-instances --image-id $ami --instance-type c7g.large --key-name shop-lab --security-group-ids $sg --block-device-mappings 'DeviceName=/dev/sda1,Ebs={VolumeSize=20,VolumeType=gp3}' --tag-specifications "ResourceType=instance,Tags=[{Key=Name,Value=$name},{$tags}]" "ResourceType=volume,Tags=[{$tags}]" --query 'Instances[0].InstanceId' --output text --profile $prof --region $reg
}
aws ec2 wait instance-running --filters Name=tag:Project,Values=isolation-lab --profile $prof --region $reg
"sg=$sg myip=$myip"
aws ec2 describe-instances --filters Name=tag:Project,Values=isolation-lab Name=instance-state-name,Values=running --profile $prof --region $reg --query 'Reservations[].Instances[].[Tags[?Key==`Name`]|[0].Value,InstanceId,InstanceType,PublicIpAddress,PrivateIpAddress]' --output text
