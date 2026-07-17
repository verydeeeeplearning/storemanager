import * as SecureStore from 'expo-secure-store';

import type { ProtectedQueueStorage } from './secure-offline-queue';

const QUEUE_KEY = 'storeos.protected-offline-queue.v1';
const OPTIONS: SecureStore.SecureStoreOptions = {
  keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY,
};

export const secureStoreQueueStorage: ProtectedQueueStorage = {
  isAvailable: () => SecureStore.isAvailableAsync(),
  read: () => SecureStore.getItemAsync(QUEUE_KEY, OPTIONS),
  write: (value) => SecureStore.setItemAsync(QUEUE_KEY, value, OPTIONS),
  remove: () => SecureStore.deleteItemAsync(QUEUE_KEY, OPTIONS),
};
