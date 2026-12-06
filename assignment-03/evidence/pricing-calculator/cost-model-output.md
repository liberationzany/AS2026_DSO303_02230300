
## baseline
| Service | Normal month | Exam month | Year (10 + 2) | Share |
|---|---:|---:|---:|---:|
| Amazon Aurora PostgreSQL | $499.97 | $499.97 | $5,999.64 | 51.2 % |
| Amazon CloudWatch | $159.03 | $421.37 | $2,433.04 | 20.8 % |
| Amazon VPC (NAT) | $94.03 | $94.62 | $1,129.54 | 9.6 % |
| AWS Backup | $38.20 | $38.20 | $458.40 | 3.9 % |
| Amazon CloudFront | $29.48 | $67.25 | $429.30 | 3.7 % |
| Amazon S3 | $28.65 | $28.65 | $343.80 | 2.9 % |
| AWS X-Ray | $17.28 | $21.62 | $216.04 | 1.8 % |
| AWS WAF | $14.60 | $24.80 | $195.60 | 1.7 % |
| Amazon API Gateway | $12.50 | $31.63 | $188.26 | 1.6 % |
| Amazon DynamoDB | $5.83 | $29.94 | $118.18 | 1.0 % |
| AWS KMS | $5.50 | $5.50 | $66.00 | 0.6 % |
| AWS Lambda | $1.82 | $18.74 | $55.68 | 0.5 % |
| Amazon SES | $1.60 | $5.60 | $27.20 | 0.2 % |
| Amazon SQS | $1.60 | $1.60 | $19.20 | 0.2 % |
| AWS Secrets Manager | $1.40 | $1.40 | $16.80 | 0.1 % |
| Amazon Route 53 | $0.90 | $0.90 | $10.80 | 0.1 % |
| Amazon Cognito | $0.00 | $0.00 | $0.00 | 0.0 % |
| **Total** | **$912.39** | **$1,291.79** | **$11,707.48** | 100 % |
average month $975.62 (budget $1,000: within, headroom $24.38); exam month vs budget: $+291.79; per student per year $1.46, per student per month $0.122

## optimised
| Service | Normal month | Exam month | Year (10 + 2) | Share |
|---|---:|---:|---:|---:|
| Amazon Aurora PostgreSQL | $167.76 | $305.79 | $2,289.18 | 41.1 % |
| Amazon VPC (NAT) | $94.03 | $94.62 | $1,129.54 | 20.3 % |
| AWS Backup | $38.20 | $38.20 | $458.40 | 8.2 % |
| Amazon CloudFront | $29.48 | $67.25 | $429.30 | 7.7 % |
| Amazon S3 | $28.65 | $28.65 | $343.80 | 6.2 % |
| Amazon CloudWatch | $16.44 | $25.89 | $216.18 | 3.9 % |
| AWS WAF | $14.60 | $24.80 | $195.60 | 3.5 % |
| Amazon API Gateway | $12.50 | $31.63 | $188.26 | 3.4 % |
| Amazon DynamoDB | $5.83 | $29.94 | $118.18 | 2.1 % |
| AWS KMS | $5.50 | $5.50 | $66.00 | 1.2 % |
| AWS Lambda | $1.82 | $18.74 | $55.68 | 1.0 % |
| Amazon SES | $1.60 | $5.60 | $27.20 | 0.5 % |
| Amazon SQS | $1.60 | $1.60 | $19.20 | 0.3 % |
| AWS Secrets Manager | $1.40 | $1.40 | $16.80 | 0.3 % |
| Amazon Route 53 | $0.90 | $0.90 | $10.80 | 0.2 % |
| AWS X-Ray | $0.62 | $1.49 | $9.18 | 0.2 % |
| Amazon Cognito | $0.00 | $0.00 | $0.00 | 0.0 % |
| **Total** | **$420.93** | **$682.00** | **$5,573.30** | 100 % |
average month $464.44 (budget $1,000: within, headroom $535.56); exam month vs budget: $-318.00; per student per year $0.70, per student per month $0.058

saving: $6,134.18 per year (52.4 %)
  AWS X-Ray: $206.86 per year
  Amazon CloudWatch: $2,216.86 per year
  Amazon Aurora PostgreSQL: $3,710.46 per year
Mumbai vs Singapore, Amazon VPC (NAT) (normal month): $89.62 vs $94.03 (-4.7 %)
Mumbai vs Singapore, Amazon Aurora PostgreSQL (normal month): $153.16 vs $167.76 (-8.7 %)
check: 38 calculator lines sum to $3,045.13 (the calculator's 'Monthly cost' for the whole estimate)
