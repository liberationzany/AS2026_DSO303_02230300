
## baseline
| Service | Normal month | Exam month | Year (10 + 2) | Share |
|---|---:|---:|---:|---:|
| Amazon Aurora PostgreSQL | $499.97 | $499.97 | $5,999.64 | 49.3 % |
| Amazon CloudWatch | $159.03 | $421.37 | $2,433.04 | 20.0 % |
| Amazon VPC (NAT) | $94.03 | $94.62 | $1,129.54 | 9.3 % |
| AWS Backup | $77.13 | $77.13 | $925.56 | 7.6 % |
| Amazon CloudFront | $29.48 | $67.25 | $429.30 | 3.5 % |
| Amazon S3 | $28.65 | $28.65 | $343.80 | 2.8 % |
| AWS X-Ray | $17.28 | $21.62 | $216.04 | 1.8 % |
| AWS WAF | $14.60 | $24.80 | $195.60 | 1.6 % |
| Amazon API Gateway | $12.50 | $31.63 | $188.26 | 1.5 % |
| Amazon DynamoDB | $5.83 | $29.94 | $118.18 | 1.0 % |
| AWS KMS | $5.50 | $5.50 | $66.00 | 0.5 % |
| AWS Lambda | $1.82 | $18.74 | $55.68 | 0.5 % |
| Amazon SES | $1.60 | $5.60 | $27.20 | 0.2 % |
| Amazon SQS | $1.60 | $1.60 | $19.20 | 0.2 % |
| AWS Secrets Manager | $1.40 | $1.40 | $16.80 | 0.1 % |
| Amazon Route 53 | $0.90 | $0.90 | $10.80 | 0.1 % |
| Amazon Cognito | $0.00 | $0.00 | $0.00 | 0.0 % |
| **Total** | **$951.32** | **$1,330.72** | **$12,174.64** | 100 % |
average month $1,014.55 (budget $1,000: OVER, headroom $-14.55); exam month vs budget: $+330.72; per student per year $1.52, per student per month $0.127

## optimised
| Service | Normal month | Exam month | Year (10 + 2) | Share |
|---|---:|---:|---:|---:|
| Amazon Aurora PostgreSQL | $167.76 | $305.79 | $2,289.18 | 37.9 % |
| Amazon VPC (NAT) | $94.03 | $94.62 | $1,129.54 | 18.7 % |
| AWS Backup | $77.13 | $77.13 | $925.56 | 15.3 % |
| Amazon CloudFront | $29.48 | $67.25 | $429.30 | 7.1 % |
| Amazon S3 | $28.65 | $28.65 | $343.80 | 5.7 % |
| Amazon CloudWatch | $16.44 | $25.89 | $216.18 | 3.6 % |
| AWS WAF | $14.60 | $24.80 | $195.60 | 3.2 % |
| Amazon API Gateway | $12.50 | $31.63 | $188.26 | 3.1 % |
| Amazon DynamoDB | $5.83 | $29.94 | $118.18 | 2.0 % |
| AWS KMS | $5.50 | $5.50 | $66.00 | 1.1 % |
| AWS Lambda | $1.82 | $18.74 | $55.68 | 0.9 % |
| Amazon SES | $1.60 | $5.60 | $27.20 | 0.5 % |
| Amazon SQS | $1.60 | $1.60 | $19.20 | 0.3 % |
| AWS Secrets Manager | $1.40 | $1.40 | $16.80 | 0.3 % |
| Amazon Route 53 | $0.90 | $0.90 | $10.80 | 0.2 % |
| AWS X-Ray | $0.62 | $1.49 | $9.18 | 0.2 % |
| Amazon Cognito | $0.00 | $0.00 | $0.00 | 0.0 % |
| **Total** | **$459.86** | **$720.93** | **$6,040.46** | 100 % |
average month $503.37 (budget $1,000: within, headroom $496.63); exam month vs budget: $-279.07; per student per year $0.76, per student per month $0.063

saving: $6,134.18 per year (50.4 %)
  Amazon CloudWatch: $2,216.86 per year
  Amazon Aurora PostgreSQL: $3,710.46 per year
  AWS X-Ray: $206.86 per year
Mumbai vs Singapore, Amazon VPC (NAT) (normal month): $89.62 vs $94.03 (-4.7 %)
Mumbai vs Singapore, Amazon Aurora PostgreSQL (normal month): $153.16 vs $167.76 (-8.7 %)
check: 38 calculator lines sum to $3,043.64 (the calculator's 'Monthly cost' for the whole estimate)
