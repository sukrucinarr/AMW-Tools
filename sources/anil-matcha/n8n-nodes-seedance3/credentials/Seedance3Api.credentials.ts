import {
  ICredentialType,
  INodeProperties,
} from 'n8n-workflow';

export class Seedance3Api implements ICredentialType {
  name = 'seedance3Api';
  displayName = 'Seedance 3.0 API';
  documentationUrl = 'https://muapi.ai/access-keys';
  properties: INodeProperties[] = [
    {
      displayName: 'API Key',
      name: 'apiKey',
      type: 'string',
      typeOptions: {
        password: true,
      },
      default: '',
      required: true,
    },
  ];
}
