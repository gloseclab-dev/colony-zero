export function setOperatorToken(value: string): void;
export function operatorHeaders(): Record<string, string>;
export function operatorProtocols(): string[];
export function verifyOperator(value: string): Promise<boolean>;
